# 2026-12-23, accuracy of sheets

Do the sheets of small pictures cost right answers in videos just over ten minutes, where 12 large frames are only a minute or two apart? The test of the longer videos (`2026-12-23-sheets-of-long-videos.md`) could not say.

12 new videos of 10 to 32 minutes from a public data set, 33 questions with four choices, mostly about writing, objects and actions in the picture. The rules and thresholds were written down first, and every given solution was checked against the video before the first reader; five questions with a wrong or unclear one were left out. One AI (Sonnet 5.6) per three videos, at most three calls of `frames_at` per video, the same transcript for all.

| First answer | Right | Wrong | Not found | Tokens of the readers | Looked at afterwards |
|---|---|---|---|---|---|
| 12 large frames (before) | 33 | 0 | 0 | 693,000 | 269 frames |
| Sheets (now) | 33 | 0 | 0 | 446,000 | 34 frames, 7 sheets |
| Sheets and 6 large frames | 32 | 0 | 1 | 518,000 | 25 frames, 9 sheets |

So the sheets stay as they are, and the mixture is not built: it answers no better and costs 16 % more tokens than sheets alone.

What it does not show: a small harm. All three were at the top of what the questions can tell apart, and with 33 of 33 the true rate of errors can still be about 9 %. Questions with choices are easier than open ones. One reader per video and version, one AI.
