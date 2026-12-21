# 2026-12-11, direct video links in the download cache

- For extractors that use a URL basename as an id, derive the filename and lock from a digest of the requested URL, selected page URL and video id. Different paths and queries can share the same video id. The same applies to embedded HTML video pages. The old names stay subject to normal cleanup. Extractors with site-specific ids retain their names.

- Measured: On 0.5.1 five tests failed for equal page names, percent fields in a cache folder, a changed selected link, matching file names and distinct queries. Two local HTML pages with the same basename also produced the same clip on the previous patch. All seven focused cache and lock checks passed on Windows after the fix.
- Not tested: Live websites, real Camtasia and WordPress sites, or Windows network drives.
- Open: A file under the old Generic name is fetched again once. Old files remain until age cleanup, or indefinitely with `REEL_LENS_KEEP_HOURS=0`. Replacing a video element without changing the page URL or id can still return the cached file until cleanup.
