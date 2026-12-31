# 2026-12-31, tests stay offline

On `main` after #184 `test_a_long_video_reaches_an_app_that_stops_waiting` was red once, on an Intel Mac with Python 3.12 (run 52918482362, job 163832661544): the transcript was "still not complete" after 31 calls. The real server that the test starts was downloading the recogniser of `sounds.py`, 6 MB from Hugging Face, because the guard in `conftest.py` saw only the test's own process. The log shows the start of the download and no end. That the line was slow is concluded from it; made again on Linux with a server that sends a header line now and then, the same test is red with the same message, and with these tests it is green. Not a matter of #184, it was so before.

## Measured

The whole suite in a network namespace without a way out, with a name server that wrote down who asks: 5,631 passed and 19 skipped, so nothing needs the internet. Nine tests tried all the same, through servers they start:

- Hugging Face, for the recogniser: four tests in `test_transcript_later.py` and `test_two_servers_transcribe_one_file_once`.
- PyPI, for the newest reel-lens: the four `over_stdio` tests in `test_download.py`. `REEL_LENS_UPDATE_HOURS=0` was set for them, but the SDK's client hands a server only a few variables.

Besides, `http.server` asked the network for the name of 127.0.0.2, 33 times in `test_addresses.py`.

## Changed

- `conftest.py` guards the Python processes of a test as it guards the test: names and addresses of other machines are refused at once and noted, and the test fails, even if the process swallowed the error. It is an audit hook in a `sitecustomize.py` that `PYTHONPATH` brings along, and the SDK's client passes the three variables on.
- The servers in the five tests count the recogniser as impossible to download, as `no_sound_model` does in the test's process. PyPI is no longer asked, because the setting arrives now.
- The server on 127.0.0.2 does without the name of its address.
- `test_pictures_are_made_smaller_while_whisper_works` was red in CI for #181 (job 163746319609, macos-15-intel, 3.12): the stand-in for Whisper waited 10 s for the pictures and then spoke anyway. That wait only ends a test that would hang, so it is 120 s now, and the call waits for 240 s, longer than that.
- `test_the_address_rule_does_nothing_at_a_file` is new, from the review of #184: what a step at a small file waits for is taken for the disk's, so the rule must not do anything there.

## Faults that must be red

- Each of the two kinds of servers fetches the recogniser again, or the setting for PyPI isn't passed on: every test concerned is red. With the tests from before all were green.
- In the guard, one at a time: each kind of name lookup and the connection not watched, nothing noted, nothing refused, this computer refused too, nothing passed on by the SDK's client, the note not looked at.
- Pictures made smaller only when the text is there, or once more then: red before and after. The pictures 12 s late: red before, green after.
- The address rule sleeps when a file is opened, or calls a function when a folder is made.

## Open

- Python started with `-I`, as the update check of the extension is, or with an environment without `PYTHONPATH` isn't guarded, and neither are other programs (uv, ffmpeg). The run without a network showed no request from any of them.
- Windows and macOS: only CI can show the guard there.
