# 2026-12-23, short sound goes through the encoder once as well

What changed: `_hears_its_beginning_once` kept what Whisper's encoder made of the first half minute, so that it hears it once for the language and the text. For less than half a minute of sound that never worked: faster-whisper finds the language with one frame (a hundredth of a second) more than it writes with, so the two windows were not the same. Now the language is found with the window that is written. Where Whisper is less than 85 % sure of it, it is asked again with faster-whisper's own window, as before.

Measured on Linux with 4 cores: 18 clips of read sentences in six languages take 2.07 instead of 3.02 s on average, with the same text and language. A place of a site's subtitles (20 s) takes 0.7 s less.

Without asking again in doubt the language would have changed in 9 of 510 recordings under half a minute (48 languages, small languages, accents and dialects), all below 60 %: three right ones became wrong, six wrong ones right. Where Whisper was at least 90 % sure with the new window (235 recordings), it named the same language with the old one, with at least 83 %. So the limit of 80 %, below which the text decides, is reached in the same recordings as before.

The limit for asking again was 90 % at first. A German clip of 27 s with 89 % gained nothing from this change. 85 % was the lowest of 80, 85 and 90 % at which nothing changed in the 510 recordings, and was then tried on 707 others (sentences in 81 languages and English with accents): 424 are at least 85 % sure, all with the same language as before, and one of them, in English with an accent, was at 76 % before, so its text is no longer asked. Below 85 % the language changes in 8, none of them over 53 %.

The first version stopped with "max() iterable argument is empty" for every video in which nobody speaks: the voice check leaves nothing of it, one frame is all there is, and leaving that one out gave Whisper nothing to find a language in. A review found it, because all recordings measured above have a voice. With a single frame Whisper is now asked as faster-whisper does it. 83 sounds, 75 of them without a voice, from 1 to 75 s: the same transcripts as before this change.

## Open

- In doubt it still takes as long as before.
