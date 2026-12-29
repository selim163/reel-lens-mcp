# 2026-12-23, small text in calm videos

A third step after "short moments in calm videos" of the same day, from reading it.

What changed: a scene that the search found stays on the sheet, or among the single frames, when another scene looks the same in the small grey pictures of the sheets (`sheets._without_repeats`). Those are 96 pixels wide. A single line of small text, such as a red "Wrong password" under a field, is often gone in them, so its scene counted as the page that was there already. The search compares pictures of 240 pixels and had told the two apart.

Measured (Linux, 4 cores):
- A page of text in 1080p, a line of text put on it in 60 places each. How many of those the search for scenes sees were left out: 14 of 58 in red with 16 pixels, 21 of 58 in grey with 18 pixels, 2 of 60 in red with 20 pixels. In a clean recording none is left out now; where compression noise makes the page itself look different, one still can be.
- Two made screen recordings of 14 minutes with 4 pages and 6 messages of a second, each a red line of 16 pixels: 0 of 6 messages shown, now 2 of 6, as many as before the search moved into the sheets. The search saw no more of them in its 3 seconds.
- Five others with larger messages: the same number as before. The time stays the same.
- By the reviewer: eleven long videos, six of them real, have as many pictures and tokens as without this change. In a made recording with such noise (14 minutes, 4 pages, red line of 16 pixels) 2 of 6 messages are shown, 4 of 6 before the search looked in every calm video; the scene and its page differ by 0.0014 there, and 0.001 counts as the same.

The price: a page with such a message may be there once more than needed, because nobody can tell whether the look before it showed the message or not.

Tried and dropped: keeping the search's larger picture of every look as well, to compare the two exactly. It cost 0.6 s for each long video. By the reviewer: larger grey pictures don't tell noise from a message either, and keeping every scene nearly doubles the pictures (6 pages: 22 instead of 11).

Not tested: Windows and macOS, messages in real recordings.

Open: the noisy recording had 9 of the 12 places for frames in use; the free ones could take such doubtful scenes.
