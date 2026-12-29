# 2026-12-23, deadline tests on a busy computer

Tests only. Three tests of `tests/test_download_budget.py` failed now and then where other programs kept the processor
busy, and passed alone: the smaller version of a portrait video after a large one that takes too long (from the site and
through ffmpeg), and the second call for a video whose site dripped.

- Reason: their deadline of 1.5 s has to hold something that still works, a whole small download or the request to the
  site. On 4 cores a plain download takes 0.15 to 0.2 s, next to ten busy programs 0.3 to 0.6 s (measured). Half of 1.5 s
  was then too short.
- The new fixture `fitting_deadline` first times a plain download on the computer as it is and takes six times that as
  the deadline, at least the 1.5 s of before. What the tests ask for is the same: the same bounds after the deadline, the
  same message, the same file.
- The test of the site that drips also waits 3 s instead of 0.3 s for the next byte, like its neighbour that asks all
  kinds of such sites at once: the busy test site sent it too late, the connection ended early and nothing was left to
  look at. It now also checks that the first connection is still open after the second download.

Measured on 4 cores next to ten busy programs: before, one or two of these tests failed in each of 3 runs; after, none in
6 runs. Five deliberate faults in `download.py` (the large version may take the whole time or nearly, no deadline or a
late one while the site answers, a thread that holds up the exit) still turn them red.

Open: Windows and macOS only through CI.
