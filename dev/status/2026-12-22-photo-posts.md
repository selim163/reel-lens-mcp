# 2026-12-22, photo posts

The photos of TikTok and Instagram posts are shown. Until now they were at most counted (`2026-12-22-page-details-and-own-files.md`).

## Before, reproduced with rebuilt pages

- TikTok, a link with `/photo/` in it and a short link that leads there: "Unsupported URL", because yt-dlp's TikTok extractor takes `/video/` only. The same number under `/video/` gives the same post.
- TikTok, the post under `/video/`: the music alone. Without music "No video formats found" and the advice to update yt-dlp.
- Instagram: a single photo ended with "There is no video in this post", a row of photos with our own sentence that they can't be shown.

## What changed

- yt-dlp has the photos with the page and leaves them out. `details.complete` keeps their addresses from the two methods it already wraps: TikTok's `imagePost.images[].imageURL.urlList`, Instagram's items with `image_versions2` and no video. It asks the sites for nothing more. When a method or a field changes, posts come as before.
- `photos.py` (new) loads them through the reader of the preview images, so with yt-dlp's cookies, proxy, certificates and the same deadline. Stricter than for a video: HTTPS only, port 443, a public name, no IP address and no name of a home network, checked for the address the site gives and for the one a redirect ends at. A photo has at most 10 MiB and 25 million pixels and is a JPEG, WebP or PNG; all photos of an answer together stay under `REEL_LENS_MAX_FILESIZE_MB`. Nothing is stored.
- The answer has the photos in place of still frames, also when the page names a video: 12 at a time, at most 20,000 tokens, more with `frames` or from one on with `number`. A photo asked for alone comes 1.5 times as large, for small text. In a post with videos and photos the videos keep the first numbers.
- A post whose music fails still shows its photos. They never stand in for a video that was asked for and failed.

## Measured

- 12 photos of 1080 x 1920 come as 576 x 1024 and need about 9,400 tokens, one alone (864 x 1536) at most 1,600.
- The tool list has 4,639 of the 4,640 characters its test allows.
- 74 deliberate faults. Eleven were not caught at first: two were needless code, now gone, one line went back to what it was, the others have tests.
- Whole suite on Linux with Python 3.13: 3,484 passed, 11 skipped. With the oldest allowed versions (Python 3.11, Pillow 10.0, PyAV 14.1, yt-dlp 2026.7.4) the tests of this work, of page details, preview images and `test_server.py`: passed.

## Not tested: needs a real computer

This environment can't reach the sites. The form of their pages comes from yt-dlp's code, from gallery-dl's code (read, not run) and from saved answers in public issues. To check, with public posts and without cookies:

1. TikTok: a `/photo/` link, a short link from the share button, a post without music, a post with more than 12 photos.
2. Instagram: a single photo, a row of photos, a post with photos and a video.
3. For each: do all photos arrive, is their order right, are text, music and place there? `No photo could be loaded (HTTP 403)` would mean that the picture servers want other headers; `ValueError` can mean a format (HEIC, AVIF) or an address the check turns away.
4. TikTok's photo posts can have a headline of their own (`imagePost.title`). Does the text yt-dlp gives contain it? If not, it has to be added.
5. When the site asks for a sign-in, the message has to say so as for a video.

## Known limits

- Every connection for a photo goes by the rule of `2026-12-22-address-rule.md`. The stricter one for photos is asked for the address the site gives and for the one a redirect ends at, not for those in between.
- TikTok and Instagram only. X, Reddit, Threads and others: not looked at.

## Open

- CLAUDE.md and AGENTS.md: their lists of files lack `photos.py`, besides the ones the earlier note names. That is the maintainer's merge.
- The READMEs and the changelog say nothing about photo posts yet. A sentence for all 20 READMEs and the changelog entry are ready and follow after the check on a real computer.
