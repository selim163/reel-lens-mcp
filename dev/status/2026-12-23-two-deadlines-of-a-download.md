# 2026-12-23, two deadlines of a download

One test. yt-dlp now works in a process of its own, which has deadlines too: 2 minutes until the site has described the
video, 15 minutes for everything (`loader.py`). The download in it keeps its own of 10 minutes (`download.py`), which
looks at the clock between two blocks and requests.

- `test_a_download_ends_at_its_own_deadline_first` holds the order: a site that sends without an end is stopped by the
  download's own deadline, with its message, in one process that ends and leaves nothing. The outer deadline is for what
  looks at no clock and stays at least a minute later. Three deliberate faults turn the test red: the outer deadline
  earlier than the inner one, the time for the pages longer than the whole download, and no inner deadline.
- Next to ten busy programs on 4 cores, all tests of `loader.py`, `helper.py`, `pages.py` and the proxy passed in 3 of 3
  runs, and those of the download's deadline too (see the note on deadline tests on a busy computer). No limit was
  changed for that.

Open: Windows and macOS only through CI.
