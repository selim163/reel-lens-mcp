# 2026-12-23, short moments in calm videos

A second step after "short moments among few slides" of the same day, from its review.

What changed: the search for scenes now runs inside `sheets.overview` (`short=True`, for a whole video only), wherever the looks show no more than 48 different pictures (`CALM`), and its moments join the looks. So a message that stands for a second also gets its small picture on a sheet, and with up to 12 pictures in all they still come in full size. `server._with_slides` and the `seen` of `_frame_times` are gone: one list of moments instead of two that had to be joined.

Why: the limit of 12 counted pages, messages and pages somebody goes back to. With six messages in the recording it was reached at about nine pages, and from there on the sheets showed 0 to 2 of 6, as before that step. A recording that goes back and forth between two pages has only two different pictures, but was above 12 as well; its second look at a page is now left out when that brings it down to 12 (`Overview.once`), and the report says "one that looks like an earlier one is left out".

Measured (Linux, 4 cores): made screen recordings, 1080p, messages of a second each; how many of them the AI is shown.

| Recording | Single frames only | Sheets | Search up to 12 pictures | Now |
|---|---|---|---|---|
| 20 minutes, 6 pages, 6 messages | 3 | 2 | 5 | 5 |
| 20 minutes, 9 pages, 6 messages | 2 | 2 | 2 | 4 to 5 |
| 20 minutes, 12 pages, 6 messages | 0 | 2 | 2 | 3 to 4 |
| 20 minutes, 13 pages, 6 messages | 0 | 0 | 0 | 3 |
| 20 minutes, 16 or 24 pages, 6 messages | 0 | 0 | 0 | 1 |
| 11 minutes, 8 pages, 6 messages | 4 | 1 to 5 | 4 to 5 | 6 |
| 11 minutes, 11 pages, 3 messages | 1 | 1 to 2 | 1 to 2 | 3 |
| 60 minutes, 6 pages, 6 messages | 0 | 2 | 2 | 2 |
| 60 minutes, 20 pages, 6 messages | 0 | 0 | 0 | 2 |

No page was lost in any of them. Time of the whole call without the transcript: 5.5 to 7 s for 20 and 60 minutes, where it was 2.4 to 4.4 s with the sheets alone and 6.7 to 8.2 s where the search ran after them. Six real videos of 10 to 18 minutes: the same number of pictures and tokens as before, at most 0.2 s more.

25 faults planted in the new lines; one of them changes nothing that can be seen, each of the others has a red test.

## Open

- The search looks at every second only while its 3 seconds last, about ten minutes of 1080p, and at keyframes after that. So in longer recordings a message can still be missing, and the report says so. With four threads, as the sheets have them, it would get about three times as far; not built.
- A recording with one keyframe in twenty minutes still comes as single frames after about 30 s, as before.
- Windows and macOS: not run.
