# 2026-12-22, download only what is needed

Builds on `2026-12-22-subtitles-and-preview-images.md`.

## What changed

- `frames=0` in `watch_video` and `watch_file` (it was refused before): no frames, only the words. `watch_video` then downloads the sound alone where the site offers it, under a name of its own (`<site>-<id>.sound.<ext>`), so a later call that wants frames never takes it for the video. A whole video in the cache is used as it is. On a refusal the same steps follow as for a video (one file with picture and sound, then the site's subtitles), but the refused sound is not asked for twice. `frames=0` with `transcribe=false` is refused.
- `format_choice()`: the best version up to 1080p that fits the size limit, a tenth of it left for the sound, as far as the site tells sizes. Before, a video whose 1080p version was over the limit was refused although 720p was there. When nothing fits or nobody knows the sizes, the choice is the old one.
- Hints for `VIDEO_UNAVAILABLE`, and the wait a site asks for (`Retry-After` with 429 or 503) in the message. reel-lens does not wait itself: the app's patience is unknown, and the user may prefer another video.
- A transcript that fails for lack of memory says so (`server._transcript_error`): Python's `MemoryError` has no text, so the report read `failed ().` Checked with raised errors, not on a computer that really ran out; when the system ends the process itself, no message is possible.
- The READMEs in all 20 languages say in the Tools section how to ask for the words alone and what a partial result is. That closes the open point in `2026-12-22-subtitles-and-preview-images.md`. The translations are mine and not checked by native speakers.

## Decisions

- `frames=0` instead of a new parameter: the tools' schema is sent with every chat, and this costs 9 words per tool.
- No sound-free download for `transcribe=false`: the sound is a few percent of the video, and the next question about the same video usually wants it.

## Tests

- 23 new cases on a local site. 19 deliberate errors in the new code: 17 caught by `test_extras.py`, one by `test_server.py`; the last one (skipping the look at the formats before choosing the sound) changes only a line in the log.
- Three existing tests now expect 0 instead of 1 as the lower limit of `frames`, and the stand-ins for `download` take any arguments.
- Full suite on Linux, Python 3.13: 2283 passed, 11 skipped.

## Open

- The portrait-video change has a `format_choice()` of its own (short side up to 1080 for portrait videos). Together: its portrait choice first, then this one.
- Not tested with a real site.
- After the review of 2026-12-22: when the site had described the video and only a stream answered 404 or 410, the answer no longer says that the video was deleted.
