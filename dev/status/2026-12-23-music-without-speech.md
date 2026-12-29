# 2026-12-23, songs and other sound without speech take less than in 0.5.3

What changed, both in `_hears_its_beginning_once`:

- Where the voice check hears nobody, no language is looked for. One empty frame is all faster-whisper has then, and it had the encoder work half a second on it, for the same answer every time ("English, 35 % sure"). The report names no language any more where nobody was heard.
- Where Whisper is less than 85 % sure of the language, it is first asked whether anyone speaks at all (`_hears_no_speech`): the first step of the decoder says so, before any language and any word, in a tenth of a second. Above `LANGUAGE_NO_SPEECH` no other language could win by its text, so neither the second window nor the texts in up to three languages are made.

Measured with the model `small` on 4 virtual cores, Linux, the first 20 s of 40 songs (a free music archive), transcript and sounds without the frames: 39.5 s for all together, 53.2 s before this change, 59.6 s in 0.5.3, which doesn't listen for sounds. 25 of the songs have no voice for the voice check: 0.3 s each instead of 0.35 to 0.9, and 0.67 in 0.5.3.

The texts are the same but in two songs in which Whisper tries again at random, before and now. Of 1,217 recordings of speech (81 languages, accents, dialects) the window with one frame more gave another language in 17, and in none of these does Whisper hear no speech; of 150 others in doubt it does in two, whose language is the same with both windows.

## Open

- A song with a few words in it, in doubt but above the limit, still takes up to a second longer than in 0.5.3, because the texts decide there.
- Not measured: other models, Windows, macOS, graphics cards.
