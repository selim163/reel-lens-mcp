# 2026-12-22, subtitles and preview images

Builds on `2026-12-21-partial-downloads.md`. When a site refuses a video's sound or picture, it usually still answers for its subtitles and its storyboard (sheets with a grid of small stills, which players show above the time bar). In the report that started this work (YouTube, HTTP 403 on the sound) the storyboard could be fetched.

## What changed

- New module `extras.py`: `offers()` reads from yt-dlp's info which subtitle files and which storyboard a site lists, `captions()` and `preview_images()` fetch and read them. `download.site_reader()` does the requests with the same cookies, proxy and certificates as the download.
- `VideoMeta.offers` carries that list. `VideoMeta.missing` can now also be `both`: then `DownloadError.meta` holds a `VideoMeta` without a file, and `server._analyse` answers with subtitles and preview images only, or with the error when there are none.
- When no format fits (YouTube lists only preview images for some clients), yt-dlp raises before it hands out what it knows. `info_without_streams()` asks once more with `ignore_no_formats_error`.
- The report says "The transcript is the site's subtitles, not made from the sound" and "The images are the site's small preview images, not frames of the video". Images are labelled "Preview image n at about m:ss", never "Frame", and the size in pixels is stated.
- When the transcription itself fails and the video is complete, the site's subtitles step in next to the note on the failure.

## Decisions

- Order of the tracks: subtitles in the spoken language, automatic captions in it, any other subtitles; at most two are tried. Automatic captions translated by the site are never used. The spoken language comes from the sound streams (yt-dlp overwrites the video's own field when it chooses formats), else from YouTube's `-orig` mark.
- json3 before VTT, because YouTube's VTT repeats each line of automatic captions.
- No answer from the title, the description and the thumbnail alone: none of it shows what happens in the video, and an answer built on it would look like a watched video. The error stays.
- Protected (DRM), private, live and too long videos stay errors: this is a way around a failing server, not around a refusal to show the video.
- Limits: 5 MB per file, 30 s for everything together, sheets up to 25 million pixels and only as JPEG, WebP or PNG, http and https addresses only.

## Measured

- 53 new tests, most with a site of their own on 127.0.0.1. The first version of the patterns for subtitle files took quadratic time on files made for that (2.2 s for 20 KB of `<`, so hours for 5 MB, and the whole server waits); found in my own review, now linear, with a test. 22 deliberate errors in the new code, all caught.
- Full suite on Linux, Python 3.13: 2260 passed, 11 skipped.

## Not tested

- A real site. The formats come from yt-dlp's source (YouTube and Twitch storyboards, YouTube's `json3`); this environment can't reach video sites.

## Open

- How often sites that refuse a stream still answer for these files: the run over the fixed list of videos will tell.
- The READMEs don't mention partial results yet.
