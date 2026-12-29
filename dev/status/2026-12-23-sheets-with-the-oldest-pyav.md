# 2026-12-23, sheets with the oldest PyAV, and recordings of twelve hours in the joint state

What changed: the sheets of long videos work with PyAV 17.1, the oldest version `pyproject.toml` allows. A picture that the decoder hands out only at its end had no time base there, so its time was not a number and every thread that looked at keyframes ended at the first one. All of the video was then decoded instead, which takes longer, and without time for that there were no sheets. Such a picture now gets the time base of its track; with newer versions it is the same one as before. `test_a_part_that_is_no_longer_than_others_is_not_called_unreadable` is red without the line, with the oldest versions only (CI job `lowest`).

Also new here: the commits for recordings of up to 12 hours, put on the joint state by their author and read again line by line against what the security review passed. Only the times without brackets in four comparisons, two lines of imports and the places of `LONGEST_MINUTES` differ.

Measured, Linux, 4 cores, a made-up sound of 12 hours (a minute of a clip, 20 s of silence, 10 s of noise, over and over):
- Recognising the sounds: 153 s and 0.2 GB on top of the sound. The note on twelve hours has 552 s, from before several runs worked at once.
- Looking for speech without text, with no line in the transcript at all, the worst case: 140 s and 0.5 GB.

Tests, Linux: the 15 test files these changes touch without a system ffmpeg (1577 passed) and with the oldest versions on Python 3.11 (1576 passed and the one above red, which is green now with all 204 of its file).

Open: the whole suite on the final state, real Windows and macOS.
