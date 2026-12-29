# 2026-12-22, quiet voices and silence

## What changed

- `_levelled` in `transcribe.py`: before the check for missed speech (sound of up to 10 minutes) each half second is brought to about the same loudness, at most 100 times as loud, and not where there is next to nothing. The first pass still gets the sound as it is.
- `_run` answers for a track with a peak below 0.0005 without a model; the report says "the sound track is silent".

## Measured (4 CPU cores, Linux)

- Voice check on a voice between two louder ones, share of it found, before and after: noise at -60 dB, voice 35 dB quieter 5 % and 84 %, 40 dB 0 % and 84 %, 45 dB 0 % and 58 %; noise at -50 dB, 35 dB quieter 0 % and 64 %.
- Whole transcripts, small model, three LibriSpeech voices at -30 and -38 dB, noise at -80 dB: 1 and 58 of 72 words. With the tiny model and noise at -60 dB the words still fail, but 19 instead of 5 of 18 places are named as speech without text.
- Counter-test: 400 everyday noises (ESC-50, eight of each of 50 kinds) at three levels between two voices: 1.2 s of 2000 s taken for speech before, 0 s now. Four mixes of speech and noises (568 s): the same text, one false "no text for speech" less.
- A whole recording that is quiet was no problem: the voice check hears speech down to a peak of 0.002.

## Not tested

- Real interviews. Two people who talk at once.

## Open

- Sound over 10 minutes has no check for missed speech, so quiet voices are missing there as before.
