# 2026-12-23, the limits in the joint state

The process for media files, the limits for every program that has to do with a video (both see 2026-12-22, limits for media), the rule for model names and the oldest versions of PyAV, CTranslate2, urllib3 and brotli came together with everything else that was built after 0.5.2, also with the process of its own for yt-dlp (see 2026-12-23, yt-dlp in its own process).

## Media files

- **Sound ends at its limit instead of being refused.** The process was made to refuse longer sound, the joint state transcribes as much as is allowed or fits into the memory and says where the text stops. That stays. This corrects one line of the note on limits for media: `transcribe.decode_audio` now ends after the seconds it is asked for.
- **It comes a minute at a time.** `decode_audio` gives the sound piece by piece, the process joins the pieces to blocks of a minute (`reader._blocks`), and the server puts them into `long_audio.Sound`. So the process never holds a long recording, and the server only the one copy it keeps.
- **`Settings.from_link`** says whether the file at hand is a download, also when it is opened by its path. `longest_sound_s` is then `REEL_LENS_MAX_MINUTES` and 10 seconds, because sites round the length down; for the user's own files at least 240 minutes as before. Everything that needs the limit asks there: the transcription, the cache, the report.
- **Two more looks into a file go through the process**: where its data end (`cut_short.data_ends`) and where a stream lacks pieces (`gaps.find_gap`). A test forbids the server to open a file during whole calls.
- Older pictures (`Frame.since`) come through the process with their real time. `frames_at` names the moments without a picture, why, and after that the note on older pictures.
- `reel-lens-mcp --doctor` asks `models.own_model` too, so that it doesn't tell of a folder the transcript would not use.
- In `test_transcript_later.py` the stand-in for the start counts its call as waiting, as `follow()` does. With the time a process needs to start, the run ended before the call that waited for it was counted, and began again without end.

## Two kinds of limits side by side

`limits.Program` is for a program, `helper.Helper` for a process of reel-lens with all it starts. For a download both hold: yt-dlp works in a Helper, and each program it starts is a Program.

- **One group of processes for all of it.** A Program gets a group of its own, but Helper counts and ends the group of its process. So in a process of `helper.py` a Program stays in that one (`limits.groups`). Its memory counts with yt-dlp's, 2.5 GB together by default, and it ends with the process, also when the server is killed. This corrects one line of the note on limits for media: an ffmpeg that is just joining parts doesn't go on after the server has ended.
- **The deadline of a download** hangs on the `wait()` of the ffmpeg yt-dlp starts (`download._hook_ffmpeg`). It knows the one of Program and asks it to watch for the time that is left, because with a timeout `wait()` doesn't look at the memory. The ten minutes of a Program don't hold there, the deadline does.
- **`keep_holes`** changes what ffmpeg gets before its inputs and leaves alone what stands behind them, which ends a file that grows over the limit.
- `test_no_program_is_started_past_the_limits` names three more places: `helper.py`, which has limits of its own, and two in `doctor.py`, which start nothing that reads a video.

## Checked

- Linux, whole suite: 4419 passed and 15 skipped with ffmpeg on the PATH, 4417 and 15 without. With the oldest versions `pyproject.toml` allows 4413 and 17; two were red there, in `test_hdr.py` (see below), and pass now. Branch coverage 95.93 %.
- 192 tests of times and ends twice next to six programs that keep four cores busy: none red.
- A link whose stream ffmpeg fetches itself, 2 KB with a table of 67 million pictures: ended at 2.5 GB after 3 seconds with a message, also with a small starter in ffmpeg's place. The server stays below 60 MB.
- 1.2 million pictures at the same place of a small file, joined with sound: ffmpeg wrote 1.2 GB before it stopped at the limit of 500 MB for each file, and the download is refused.
- The server ended with SIGKILL, alone and with its group, and with SIGTERM, while ffmpeg waited for a site: nothing was left after 0.01 seconds, also behind a starter.
- The rule for the user's own network: none of 22 ways got through, with ffmpeg on the PATH and without, and the three good ones still load.
- 22 deliberate faults in the process for media files and 11 in what joins the two kinds of limits, all noticed now. Four of the first went unnoticed at first and have tests: sound in blocks (twice) and a first picture that comes late when the time for the others is up (twice).
- Time of a whole call without a transcript, 30 seconds of 720p from a server on the same computer (medians of five): a file 1.61 seconds (1.57 without the limits for programs), a link to it 2.94 (2.96), HLS 3.02 (2.94).
- The process for media files, before the other limits came in: the same frames, scenes and reports as without it for videos of 21 seconds and 20 minutes, and the same samples for sound of 21 seconds, 20 minutes and 3 hours. Sound of 3 hours: 28 seconds to read instead of 33, 339 MB in the server instead of 396, and 96 MB in the process.

## Good to know

- `decode_audio` is a generator now. Tests that change something in this process use `conftest.sound_of`, everything else `reader.load_audio`.
- `TooSlow` has two meanings in `download.py`: its own is for a site, `limits.TooSlow` for a program.
- PyAV 17 converts to BT.2020 only when the frame itself names it. `test_hdr.py` writes its videos that way now; before, the oldest PyAV was 14, where these tests don't run. The colours reel-lens gives are the same with PyAV 17.1 and 19.

## Open

- When the time of a program is over inside a process of `helper.py`, only the program itself ends at once. What a starter has started goes on until that process ends, at the latest with the call. The memory limit ends all of it at once.
- `helper.py` and `limits.py` each know how to end a group and make a job of Windows. One of them is enough.
- Not run on Windows and macOS yet. Several calls at once have the limits each, and the check for free memory before a transcript doesn't count that.
