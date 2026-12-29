# 2026-12-22, limits and sources of site content

Conditions of the independent review of the subtitles and preview images (`extras.py`), each with a test that failed before.

- Preview images are scaled down to `REEL_LENS_FRAME_MAX_SIDE` like frames, and all of one answer stay under 5 MB (`PREVIEW_BYTES`). Before, a site chose the size: twelve images of 4900 x 4900 pixels came to 57 MB in one answer. YouTube's are far below both limits.
- When the site's subtitles stand in because the transcription failed, the line on the transcript gives the reason and says that the words are the site's, also when the picture is missing. Before, a complete video did not say whose words they were, and with a missing picture the reason was lost.
- An answer without picture and sound ends with our own advice only (`DownloadError.advice`); the reason is in the line on the partial result, and the full message goes to stderr. The tests that expected "Why the download failed" expect the new line.
- Tests now also hold the 5 MB limits at the calls (`CAPTION_BYTES`, `SHEET_BYTES`).

## Open

- The 30 s for everything a site shows besides the video are not kept while a server sends the header of its answer slowly. The read of the page has the same gap; both belong in one change of their own.
- Errors without any result (`server._download_error`): our advice first, then yt-dlp's message as one quoted line of at most 700 characters that is called untrusted.
