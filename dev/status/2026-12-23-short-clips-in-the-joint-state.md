# 2026-12-23, short clips in the joint state

What changed: the faster listening for short sound, for sounds and for a site's subtitles is part of the joint state now. In `sounds._scores` two changes met, the rules for hours of talk and the shortcut that listens to what is around the windows only where a sound can count. Joined, the shortcut also asks whether the scores that may be a bird or talk (`BIRD_OR_TALK`) are high enough, because such a window can still become a bird. 400 made recordings give the same table with and without the shortcut, with one run and with four; 14 with the real model differ by at most 0.00000006.

`2026-12-23-sounds-in-a-third.md` says that the result is the same bit for bit. That holds for the recordings it names. A review found 26 of 259 short ones with another last digit (at most 0.00000012, because one run now computes on one thread instead of four), and the same sounds in all of them.

Three tests came with it. No test had noticed when a window had to reach half or all of a sound's limit instead of three quarters, when what was heard for the first subtitles was left out for the second, or when a short remark counted for speech that follows much later. The one for the window also holds the limit of the shortcut.

The note about a transcript that ends at the limit names `REEL_LENS_MAX_MINUTES` only below its highest value (`config.LONGEST_MINUTES`).

## Measured

`watch_file` over the real server, Linux, 4 cores, model `small`, no graphics card, against 0.5.3, medians of 4 or 5, seconds. This is the state before the work on short clips (`2026-12-23-what-a-call-does-meanwhile.md`), and the calls came without fixed pauses, which can make 0.5.3 look slower. The changelog has the later figures.

| Clip | First call of a server | Further calls | Further calls, two cores |
|---|---|---|---|
| 8 s | 5.6, now 4.1 | 3.9, now 2.6 | 5.1, now 4.1 |
| 27 s | 9.8, now 7.4 | 4.6, now 6.1 | 10.2, now 10.5 |
| 1 min | 18.0, now 15.1 | 8.9, now 11.6 | 19.2, now 21.2 |

Where the 1.5 s of the 27 s clip go: about 1 s is the short spinning of Whisper's threads (`GOMP_SPINCOUNT`, Linux only), the rest the sounds (0.2 s) and the process that reads the sound (0.15 s). In the clip of a minute the closer search for frames takes another 1.2 s. The short spinning stays, because of what it is for (medians of 4, and of 3 with the busy core):

| 27 s clip, further calls | Nothing else running | One core busy elsewhere |
|---|---|---|
| 0.5.3 | 5.2 | 18.0 |
| 1000 spins (as built) | 6.6 | 10.9 |
| 5000 spins | 5.9 | 15.6 |
| 20,000 spins | 5.6 | 27.6 |

## Measured again, with the work on short clips in the joint state

The same clips, five further calls each after a pause of 13 s and four first ones, in turn with 0.5.3, medians in seconds:

| Clip | First call of a server | Further calls | Further calls, two cores |
|---|---|---|---|
| 8 s | 4.6, now 3.0 | 3.3, now 2.1 | 4.7, now 3.5 |
| 27 s | 8.2, now 4.6 | 5.2, now 3.7 | 8.8, now 7.5 |
| 1 min | 14.9, now 10.3 | 9.1, now 9.1 | 18.9, now 18.5 |

This computer is faster than the one behind the changelog's figures; the ratios are much the same. The short spinning is there only while other programs need the cores now (`2026-12-23-waiting-as-long-as-the-computer-allows.md`).

Joined by hand: the process that makes the contact sheets, the search for short moments in them and the pictures of what it finds all get more time while Whisper listens (`slowed`), as the search for single frames does; few slides still come as single frames (`_few`). Six made recordings of 12 minutes with messages of a second show as many of them as before or one more, in about 2 s less per call.

## Open

- Windows and macOS: not measured.
- The clip of 27 s was one where Whisper is asked twice for the language in the first table (below 90 % sure with the first window; the limit is 85 % now).
