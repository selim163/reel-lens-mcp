# 2026-12-22, time of older pictures

Found while testing answers to everyday questions about videos: `frames_at` gives the picture on screen at a moment, which is the newest one up to then. Where pictures are missing, or the sound goes on after the last one, that picture can be many seconds old, and it came as "Frame at 0:05 (5.00 s)" without a word. Seen on self-made clips in MP4, MKV and MPEG-TS, with a gap of 4 s and with a picture that ends 9 s before the sound.

- A picture more than a second older than its moment now says so next to it ("Frame at 0:05 (5.00 s), picture from 2.90 s"), and one line in the answer says what that means. The time is rounded up to hundredths: rounded down, it would be just before that picture, and `frames_at` would give the one before it there. It leaves open whether the screen stood still or pictures are missing: the file does not tell, and in screen recordings that keep a picture only for each change the first is the rule.
- The limit is 1.1 seconds (`OLD_PICTURE`), so a video with one picture a second, such as a recorded slide show, gets no note, also not at its very end, where the sound often goes on a little. A shorter gap stays unmentioned. A slide show made with one picture every few seconds gets notes: they say when the slide came.
- `watch_video` and `watch_file` did the same with evenly spaced frames, which `scenes=false` asks for, as the `bug_report` prompt does, and which come when scene selection gives up. They say it the same way ("Frame 3 at 0:05, picture from 0:02 (2.90 s)", because those frames are named by minute and second). Frames picked by scene are taken when they come and need no note.
- Cost: nothing for ordinary videos, else one line in the answer and a few words for each such picture.
- Tests: 17 cases in `test_server.py`; all but the two that hold the limit fail on the code before.
- Open: several moments with the same older picture still get it once each.
- Not tested: real recordings with a gap, Windows and macOS.
