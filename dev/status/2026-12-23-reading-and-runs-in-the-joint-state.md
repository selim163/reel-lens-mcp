# 2026-12-23, reading and runs in the joint state

Several parts of a video transcribed at a time (see 2026-12-22, four runs) and the sound read a second at a time (see 2026-12-23, reading the sound) came to the state that reads media files in a process of its own (see 2026-12-23, the limits in the joint state).

- **The faster reading sits in `transcribe.decode_audio`**, which the process runs; the note on it speaks of `load_audio`, where it was built. The generator gives what FFmpeg has collected: once it is a second, before a gap is filled with silence, at the limit and at the end. `length` counts what is still waiting too, so a gap is measured against all sound so far.
- **What the runs share is in the server**, as before: the model, the sound and the free memory they look at. By the time they begin, the process has nothing of the sound left.
- A test that changes how sound is read uses `conftest.sound_of`, here `test_sound_that_begins_as_whisper_needs_it_and_then_changes_is_heard_to_the_end` and one in `test_cut_short.py`.

## Checked

- Linux, whole suite: 4502 passed and 16 skipped with ffmpeg on the PATH, 4500 and 18 with the oldest versions `pyproject.toml` allows, 4500 and 16 without ffmpeg. Branch coverage 96.18 %.
- The samples of 180 kinds of files, each whole, up to 2.5 seconds and damaged in eight ways, are the same as with the reading before: 1800 comparisons.
- 57 minutes of sound through the process: 7.6 and 7.9 seconds instead of 12.3 and 12.8, with the same 145 MB in the server and 85 MB in the process.
- A talk of 20 minutes, the default model, four cores: the whole transcript after 114 and 118 seconds instead of 161 and 171, the first line after 13.7 seconds instead of 10.5, because each part has one core. The server took 1.9 GB at most instead of 1.25.
- 15 deliberate faults in what was joined, all noticed now. Two went unnoticed at first and have tests: the second that waits when the limit comes, and the time left when the sound is much longer than the video.

## Open

- A signal that ends the server waits until Python can run its handler: 17 seconds, while a regular expression of 20 seconds held Python in another thread. In the joint state a handler is needed only for the process for media files, because what a download starts ends with the server anyway. If that process becomes one of `helper.py`, `limits.end_with_server` can go, and with it the wait.
- Not run on Windows and macOS yet.
