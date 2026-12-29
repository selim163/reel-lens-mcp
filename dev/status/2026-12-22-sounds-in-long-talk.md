# 2026-12-22, sounds in long talk

The line `Sounds heard` named singing or a bird about ten times in 20 minutes of a meeting, most likely by mistake. All
its numbers came from clips of 10 s, and each of those has a sound in it. In hours of talk hardly any window has one,
so a small share of mistakes adds up. This corrects the numbers of `2026-12-22-sounds-and-voices.md`.

What changed, all of it in `sounds.py`:

1. Seven classes of the recogniser no longer count for a kind, because in talk they stand for the talk itself: "Male
   singing" and "Mantra" (a drawn-out "uh", an even voice), "Beatboxing" (breath and lips at the microphone), "Bird",
   "Pigeon, dove" and "Coo" (murmuring, an echo), "Chuckle, chortle".
2. Singing has to be at least half as strong as speech, or go on while somebody speaks. In return its limit went down
   from 0.1 to 0.05, and that of birds from 0.25 to 0.2.
3. Music and birds have to show in the 10 s around a window too, not only in its 4 s.
4. The three bird classes from 1 still count where they are stronger than speech, because "Bird" is all the recogniser
   says of many birds. This came from the independent review, which found it in set A and in other clips.

The note on unsure text still counts all the classes for singing: whether there is a voice at all is another question.

Measured on 65 recordings from YODAS 2.1 (videos with a free licence: parliaments, lectures, interviews, podcasts,
sermons, reviews in German, English, French, Spanish, Italian, Polish, Dutch, Arabic, Hindi, Japanese and Korean) and
one long meeting, 41.8 hours. Limits and the split were written down before anything was counted. The rule was found in
set A and in 1,910 clips. B showed one more cause ("Beatboxing"), and C that a bird needs its surroundings; so B
is no proof for music, nor C for birds. C and D were fetched for this and taken in the order of the list. The way in for
singing under speech was found in A, after C and D had been counted, and named one more hum in B.

| Named per set, before and now | A, 14.0 h | B, 12.9 h | C, 9.6 h | D, 5.3 h |
|---|---|---|---|---|
| Singing | 129, 9 | 116, 1 | 80, 1 | 33, 4 |
| Bird | 102, 14 | 16, 1 | 22, 4 | 2, 0 |
| Laughter | 145, 87 | 48, 27 | 8, 6 | 9, 7 |
| Music | 56, 45 | 57, 28 | 70, 70 | 113, 96 |
| Applause | 42, 42 | 82, 82 | 37, 37 | 4, 4 |
| Everything else | 31, 31 | 6, 6 | 33, 33 | 24, 24 |

- What is left was checked with two other recognisers (AST, CLAP), a third one for laughter (Zencastr's), the
  subtitles and spectrograms; nobody listened to it. In C and D, 14.9 hours, about 17 of the names are wrong, a bit
  more than one an hour. 8 of them are water, 7 of these in two recordings: "Trickle, dribble" and "Spray" on a voice
  alone. 23 times wind in one interview stay undecided (gusts or cloth at the microphone).
- Of the 113 singing names that C and D had before, 5 are left: rap or a choir in music (4) and a sung "bye". At least
  two real ones are gone: a teacher singing "do re mi".
- The independent review counted 8.9 other hours in ten languages: 355 names before, 220 now, about one wrong an hour.
  Of 19 times music that are gone there, 14 were real, quiet under the talk; each of those videos has music named in
  other places.
- Applause was right before: in three sessions of a parliament 82 of 83 have "[Beifall]" in the subtitles.

The clips, 970 of 10 s that no limit was chosen on:

| | Before | Now |
|---|---|---|
| Named sounds that are there | 86.1 % | 87.6 % |
| Sounds found | 58.2 % | 59.9 % |
| Singing found, named right | 49 %, 86 % | 65 %, 90 % |
| Birds found, named right | 32 %, 14 of 17 | 37 %, 17 of 20 |
| Laughter found, named right | 41 %, 17 of 20 | 37 %, 15 of 18 |
| The same clips cut to 4 s: right, found | 88.7 %, 53.7 % | 89.6 %, 55.0 % |
| Cut into talk (10 s before, 10 s after): right, found | 83.4 %, 55.2 % | 84.7 %, 53.2 % |
| Mixed under talk, just as loud: right, found | 84.6 %, 44.1 % | 87.4 %, 42.1 % |

- In the middle of talk three kinds lose more than the 5 points allowed beforehand: birds (47 to 37 % when cut in, 24
  to 19 % when mixed), singing (45 to 37 %, 24 to 16 %) and laughter when mixed (46 to 39 %). A wrong bird every 20
  minutes is worse than a bird that is not named.
- For singing this was decided afterwards, against the plan. The plan said: if singing loses more than 5 points in the
  clips of the second set, the way in for singing under speech goes again. It lost 8.2, and it had already lost 6.3 in
  the first set when mixed (41 to 31 of 160), before the plan for the second one was written. It stayed because without
  it the loss is far bigger (27 and 4 % found instead of 37 and 16 %), so the plan had the wrong way out. The review
  measured the same in clips of its own: 3 of 157 found under speech without it, 30 with it, for about 4 wrong names in
  37 hours.
- The times are as before: half of the names reach at most 2 s beyond the sound, nine of ten at most 4 s. Complete
  silence next to a sound is never named. All 39 deliberate faults in the new lines turn a test red.

Not tested: Windows, macOS and Windows on ARM; the answer test of the first note was not repeated.

Open:

- Water on a voice alone, as above. "Trickle, dribble", "Spray" and "Gush" could count only from half the strength of
  speech, and singing from 0.05 on where there is music as well (numbers in the review). Both need recordings nobody has
  counted yet.
- Weak kinds: of the birds and of laughter 37 % are found, of tools and machines 20 %.
