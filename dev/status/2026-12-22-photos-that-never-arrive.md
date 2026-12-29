# 2026-12-22, photos that never arrive

Belongs to `2026-12-22-sites-that-never-get-to-the-answer.md`: the photos of a post (`2026-12-22-photo-posts.md`) are read through the same `site_reader()`, so its change is the fix here too. Found by the review of the photo posts: a server that redirects every 8 s held a call for over 75 s, and yt-dlp follows 20 redirects or more.

- Measured with servers on 127.0.0.1, a post of three photos whose second one gets stuck, an answer due after 25 s, stopped after 95 s. Before: redirects of 8 s each, the lines before the answer and the size of a chunk at one byte a second held the call for as long as measured. Now 25.0 s each: the answer has photo 1 and says that the rest from photo 2 on comes with `number=2`. Unchanged: a photo whose own bytes drip (25 s), and a server that says nothing (10.4 s, only that photo is missing).
- Two new tests, for the redirects and for a line without end. Both fail without the change, and the four deliberate faults in `in_time()` that matter here are caught here as well.
- Suite with exactly this code installed: 3501 passed, 11 skipped (Linux, Python 3.13).
- Open: a photo that gets stuck uses up the time of those after it, although a site often names several addresses for it.
- Not tested: real posts (this environment can't reach the sites), Windows and macOS (CI runs with the pull request).
