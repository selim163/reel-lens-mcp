# 2026-12-23, one sign over and over

What changed: where Whisper writes nothing but one sign to the end of a window ("ლლლლ", "Rrrr", "රා රා රා"), `transcribe._gives_up_on_one_sign` lets it try only once more and then leaves the window without text. Before, faster-whisper had it try five more times, each time more at random.

- When: the first try has a compression ratio above faster-whisper's limit of 2.4, and at least 95 % of its letters are the same. Vowel signs and spaces don't count, because in Indian scripts the sign is a syllable. Words that repeat themselves ("la la la") are tried again as before.
- How: `generate_with_fallback` of the model is wrapped. It gets the temperatures in two parts and puts their results together as faster-whisper does; for everything but one sign the result is the same (compared with faster-whisper itself in `test_one_sign.py`, over made-up series of results). A window that is given up is returned as "surely no speech, and unlikely", which faster-whisper passes over.
- If a faster-whisper has no such function, or one with other parameters, everything stays as it is there.

## Measured

Model `small`, int8, Linux, four cores. None of the recordings is in this repository.

To find the rule: 92 noises that the voice check takes for speech, 48 pieces with singing, 43 windows of speech in languages Whisper hardly knows, and 98 windows of talks and a meeting. 51 windows were one sign over and over: 16 noises (30 of the 92 were heard without the change in the note on the language by the text; with it 12), one song and 34 windows of speech, mostly Khmer, also Telugu, Shona, Burmese, Kannada, Breton and Bengali. The further tries took 3,104 s for them, 61 s each. The talks and the meeting needed none.

To confirm it: 48 other pieces with singing and 133 recordings of speech in 48 languages, with accents and in dialects (249 windows). Six windows were one sign: two songs, three times Bengali, once Hindi. 479 s for the further tries.

What came of the further tries was read for all 57:

- The first of them, at temperature 0.2, was good by Whisper's own limits twice: "Oh" for a howl that was "Ooooo" before, and a line for speech in Umbundu. It stays, because it might keep a long call ("Gooooal"). That it does was not shown.
- What the four later ones gave was invented or could not be read ("R.I.P.", "adaki δή meaning queer"), once syllables ("da da da bow bow") for a man who sings and snaps his fingers. In the 38 windows whose words are known, 6 words were right, in all of them together.
- That is not all they can give, as a review found: where English is mixed into a language Whisper does not know, they wrote text that was right in part in 7 of 12 recordings (most of them Twi with English), once 28 of 49 words and in other runs of the same recording none. That is lost now. Up to 10 minutes the check for missed speech gets some of it back, because the place is empty and it listens again in the language it hears there. Over ten such recordings the right words went from 69 to 46 of 430 and the invented ones from 387 to 42, in two fifths of the time. In longer recordings such a place is only named.

Before and after, nothing else running, the noises one after the other as short videos are heard:

| | Before | Now |
|---|---|---|
| the 12 of the 92 noises that got stuck | 340 s | 191 s |
| a clip of 44 s in Khmer, through `watch_file` with its check for missed speech | 151 s | 64 s |
| eleven minutes of Khmer, four parts at a time | 762 s | 327 s |
| a meeting of 12:40 min with 60 s of Khmer and 40 s of burps in it | 51 s | 53 and 56 s, the same lines |

Four of the 12 had an invented text before ("You", "Wow", "RRRRRR!", signs) and have none now. The other 80 have the texts they had, but for two on which Whisper guesses at random, before and now.

## Open

- Such a place still takes 16 s in a short video, two tries and the look for the language: Whisper writes to the end of the window before anybody sees what it is. Stopping it there would need a look at the text while it is written, which CTranslate2 does not offer for Whisper.
- Whisper has no better text for these languages. The report names such a place where someone speaks (up to 10 minutes: any; longer: see the note on speech without a line).
- Only the model `small` on Linux was measured.
