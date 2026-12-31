# 2026-12-31, tests stay offline

On `main` after #184 `test_a_long_video_reaches_an_app_that_stops_waiting` was red once, on an Intel Mac with Python 3.12 (run 52918482362, job 163832661544): the transcript was "still not complete" after 31 calls. The real server that the test starts was downloading the recogniser of `sounds.py`, 6 MB from Hugging Face, because the guard in `conftest.py` saw only the test's own process. The log shows the start of the download and no end. That the line was slow is concluded from it; made again on Linux with a server that sends a header line now and then, the same test is red with the same message, and with these tests it is green. Not a matter of #184, it was so before.

The run on `main` after #185 (52927290975, job 163861354729, macos-15-intel, 3.11) was red in `test_whisper_writes_what_no_subtitles_fit[options0-1]`: "this one tried: name lookup of huggingface.co". The test before it, `test_only_uploaded_subtitles_are_announced[automatic_captions-False]`, had got its answer without the text, because the 25 s for an answer were over, and was content with that. pytest took the stand-in for Whisper away, and the transcription that still ran asked for the real model in the next test. That the computer stood still is concluded; with the sound read 24.8 to 25.3 s later it is made again, with the same message. That is older than #185, too.

The last run for this change before it was merged (52942282185, job 163911356898, macos-15-intel, 3.11) was red in `test_without_a_network_a_call_says_so_and_a_later_one_works`, new in #185: "a call begins the next attempt at once". Its call has 3 s, in which uv gets the parts and the server starts. Here that takes 0.3 to 0.4 s. With every start of uv and the server 3 s slower it is made again: of the 26 tests in `test_first_start.py` only this one is red, also at 8 s.

## Measured

The whole suite in a network namespace without a way out, with a name server that wrote down who asks: 5,631 passed and 19 skipped, so nothing needs the internet. Nine tests tried all the same, through servers they start:

- Hugging Face, for the recogniser: four tests in `test_transcript_later.py` and `test_two_servers_transcribe_one_file_once`.
- PyPI, for the newest reel-lens: the four `over_stdio` tests in `test_download.py`. `REEL_LENS_UPDATE_HOURS=0` was set for them, but the SDK's client hands a server only a few variables.

Besides, `http.server` asked the network for the name of 127.0.0.2, 33 times in `test_addresses.py`.

With every transcription held back until its test's own part is over, and every call answering at once, ten tests of `test_extras.py` and `test_server.py` tried to reach Hugging Face in their teardown, because a transcription went on without its stand-in. Afterwards none did, and no transcription outlived its test. Looked at were `test_extras.py`, `test_photos.py`, `test_server.py` and `test_subtitles.py`.

## Changed

- `conftest.py` guards the Python processes of a test as it guards the test: names and addresses of other machines are refused at once and noted, and the test fails, even if the process swallowed the error. It is an audit hook in a `sitecustomize.py` that `PYTHONPATH` brings along, and the SDK's client passes the three variables on. The addresses this computer has in its networks count as its own: in CI on Windows (job 163905794950) `test_a_video_download_names_the_setting_and_no_part_of_it[no-host]` was red at first, because there a proxy setting without a host leads yt-dlp to all of them.
- The servers in the five tests count the recogniser as impossible to download, as `no_sound_model` does in the test's process. PyPI is no longer asked, because the setting arrives now.
- The server on 127.0.0.2 does without the name of its address.
- `test_pictures_are_made_smaller_while_whisper_works` was red in CI for #181 (job 163746319609, macos-15-intel, 3.12): the stand-in for Whisper waited 10 s for the pictures and then spoke anyway. That wait only ends a test that would hang, so it is 120 s now, and the call waits for 240 s, longer than that.
- `test_the_address_rule_does_nothing_at_a_file` is new, from the review of #184: what a step at a small file waits for is taken for the disk's, so the rule must not do anything there.
- `transcriptions_end` in `conftest.py` waits after each test until its transcriptions are over, before anything a test replaced comes back. That is for all files at one place, not only for the fixture `talk`, where it was found. It adds a condition: a transcription that never ends is red now.
- `test_without_a_network_a_call_says_so_and_a_later_one_works` measures the two attempts themselves, the one that fails and the one that works, up to the line on stderr that ends each. Both must be over in 2.5 s, without what uv and the server take on this computer without reel-lens when it is slow (`slow_here` in `conftest.py`). Another call follows the answer that a new attempt is under way only where the 3 s of the first were not enough for the attempt. Standstills of the computer don't count. In the review the first form of this was found to miss an attempt that fails 3 s too late.
- From the review of this change: the processes in `test_first_start.py`, which get an environment of their own, keep the guard; what a process notes after its test has ended is looked at when the session ends; and the comment in `conftest.py` names what else the guard doesn't see.

## Faults that must be red

- Each of the two kinds of servers fetches the recogniser again, or the setting for PyPI isn't passed on: every test concerned is red. With the tests from before all were green.
- In the guard, one at a time: each kind of name lookup and the connection not watched, nothing noted, nothing refused, this computer refused too, nothing passed on by the SDK's client, the note not looked at, a late note not looked at, a note told twice, the computer's own addresses refused, every address taken for its own.
- The starter looks up a name and swallows the error: `test_first_start.py` is red now and was green.
- No wait for the transcriptions, too short a wait, or one for threads of another name.
- Pictures made smaller only when the text is there, or once more then: red before and after. The pictures 12 s late: red before, green after.
- After a failed download: a call begins no new attempt, there is never one, the attempt or handing the call to the server takes 3 s longer, a failure takes 3 s longer or is told 3 s late, the call is lost, the answer doesn't name the reason or isn't marked as an error: red before and after. The attempt begins 3 s after the call: green before, red after. Where no attempt begins at all, that takes two minutes now.
- The address rule sleeps when a file is opened, or calls a function when a folder is made.

## Open

- Python started with `-I`, as the update check of the extension and one step of the starter are, or with an environment without `PYTHONPATH` isn't guarded, and neither are other programs (uv, ffmpeg). The run without a network showed no request from any of them, and the reviewer's record of all connections of all programs didn't either.
- A computer that stands still until an answer is due turns the tests red that expect the text in it: 47 in these four files, with the measurement above. In CI that was not seen so far, only the test that didn't mind.
- Windows and macOS: only CI can show the guard there.
