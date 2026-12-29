# 2026-12-22, choice of scenes in moving videos

What changed: `frames._select` drops the scene with the smallest loss until the budget fits. The loss was the time a
scene stands for (its own and that of the scenes it took in) times the distance to the nearest other scene. In a video
that moves all the time every sample is a scene, and the dozen that had taken in the others outweighed a page shown
for a second. Now both times count, the scene's own and the one it stands for, each up to `LONG_ENOUGH` (1 s), and past
that the second one with its fourth root. The number of frames, and so the tokens, stays the same on every clip.

Where it comes from: the review of the scene scan proposed to limit the time to 1 s and to count only as much
distance as a scene adds between its two neighbours. It gave the last scene of a video half its distance, which broke
`test_budget_drops_short_near_copies_first` and `test_repeat_coverage_never_regresses`. With that repaired both passed,
but on 36 new clips it showed 20 short moments instead of 26. So the idea of the limit is the reviewer's, the rule is not.
About 60 rules were compared on the 36 clips, 72 more and 175 simulated ones. A first choice (without the fourth root)
failed on the next unseen clips: messages in a game 5 of 16 instead of 13 of 16. The present rule was fixed after that and
then measured once on clips made afterwards.

Measured with the same scan for both rules, "shown" means that a chosen moment lies within the event of 1 to 1.6 s:

| Clips, all made after the rule was fixed or never used for it | Before | Now | Evenly spaced |
|---|---|---|---|
| 72 recordings: code, dashboard, feed, game, vlog (two new seeds) | 47 | 58 | 21 |
| 76 recordings from the reviewer's generator (new seed) | 38 | 48 | 19 |
| 280 simulated scans from the reviewer's generator (new seeds) | 70 | 139 | not measured |
| 69 recordings of 2026-12-22, scene scan | 52 | 51 | 16 |

- Better: a page of text between cuts (1 to 7 of 8), a full page in one moving shot (0 to 4 of 4), a tile in a moving
  dashboard (2 to 12 of 12). One clip fewer each: a message in a game (11 to 10 of 16), a caption over one shot that
  moves all the time (2 to 1 of 12, by chance 3), captions in reels (2 to 1 of 8).
- Unchanged: the shots shown of 8 edited videos (92 of 167, 75 % of the running time), the longest stretch without a frame
  (1.8 frame slots), the scene benchmark of #133 with seeds 7 and 90210.
- Tests: `test_a_page_of_text_among_moving_pictures_is_shown` (red before, 10 of 12 pages missing) and
  `test_a_long_scene_outlasts_a_short_one_that_differs_a_little_more`, which holds the fourth root. No older test changed.

An independent review measured the rule on clips and motifs of its own, before and now:

- 102 instead of 80 of 160 short events, and 20 instead of 2 of 40 in clips of 5 minutes. In 33 real videos with events
  put into them: pages that fill the picture 145 instead of 86 of 198, windows over a quarter of it 77 instead of 50,
  small captions 46 instead of 39 (evenly spaced frames: 34).
- Ordinary videos at the usual number of frames are no worse: the shots shown cover 75.4 instead of 76.0 % of the running
  time of 34 real ones. Number of frames, tokens and time are the same.
- The price, with only 3 or 4 frames: a video that begins with fast cuts and then goes calm shows 21 instead of 31 of 77
  slides, a tutorial 32 instead of 46 of 193 states of its code, and 34 real videos 56.8 instead of 59.2 % of their
  running time. So few frames come only on request or in videos of up to about 18 seconds, where 77 instead of 13 of the
  160 events are found.

Open:

- No test notices `LONG_ENOUGH` at 0.5 instead of 1, a slightly other `FAINT_TEXT`, or a last frame held without a least
  duration (three changes the review made on purpose).
- A small caption over a picture that moves all the time is still found no more often than by chance. The comparison of
  whole thumbnails can't tell it from the movement.
- A new red line in a terminal that keeps printing: 3 of 8 before and now. Every new line is a scene as different as
  that one.
