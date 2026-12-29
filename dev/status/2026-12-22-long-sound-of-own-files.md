# 2026-12-22, long sound of own files

Page details, own files, photo posts and the address rule now stand on the work for long sound (`2026-12-22-long-sound-in-pieces.md`). This is the check of both together.

## What changed

- Tests: the limit for the sound of own files holds for every sound file that `watch_file` opens since `2026-12-22-page-details-and-own-files.md`, and counts what is read, not the length the file states.
- A photo post no longer gets the note "this file is NOT the whole video". For such a post the site gives the length of the song, and the post may play only a part of it.

## Measured

Highest memory of the whole process, Linux, Python 3.13, a stand-in for Whisper:

| File | Heard | Loading the sound | `watch_file` |
|---|---|---|---|
| audiobook, .m4b, 20 h | first 4 h | 628 MB | 685 MB |
| silence, .ogg, 12 h | first 4 h | 593 MB | 673 MB |
| .flac of 24 h that states 1 s | first 4 h | 588 MB | 670 MB |
| .wav of 200 KB with 1 Hz | first 4 h | 550 MB | 664 MB |

Every report says that the transcript covers only the first 4 hours and which setting changes that.

Whole suite on Linux with Python 3.13: 3,839 passed, 11 skipped. With the oldest allowed versions (Python 3.11): 3,832 passed, 18 skipped.

## Open

- A file that states a false length is reported with that length (`Duration: 0:01` for the .flac above).
