# 2026-12-23, the language of the speech, by the text

What changed: when Whisper gives the language it heard less than 80 %, `transcribe._language_by_text` has it write the first 30 s of speech in up to three languages and takes the one with the likeliest text. Before, the likeliest language by the sound alone was taken, for the whole recording.

- Where: `_heard_in_its_language`, for short sound, pieces and parts alike, and for the places at which a site's subtitles are compared with the sound. Later parts take the language over (`_Spoken`). A language that the call names is never questioned.
- How: a sample of about 50 tokens per language, at the same time where the model is loaded for several runs. The rating is Whisper's own average log probability plus 0.05 times the logarithm of what the sound said. A text that repeats itself is out, because Whisper finds repetitions likely. Another language needs a lead of 0.06.
- Another language also needs a good text, rated -0.45 or better (`LANGUAGE_LIKELY`), and Whisper has to hear speech at all (`no_speech_prob` at most 0.7, `LANGUAGE_NO_SPEECH`).
- Who can take over: only the 29 languages Whisper learnt from over 150 hours of speech (`WELL_LEARNT`).
- The report then names the language without a percentage, because neither the sound's 27 % nor the 100 % of a named language would be true.

## How often it was wrong

Model `small`, int8, Linux. A transcript counts as spoilt when at least 20 points more of its words are wrong than in the right language. The recordings: sentences read aloud in 48 languages (FLEURS), talks with an accent (VoxPopuli), dialects of the British Isles (English Dialects), two languages one after the other or in turn, music before or under the speech. None of them is in this repository.

Counted first, on 1,327 recordings: 43 of 163 people who speak English with an accent were taken for speakers of another language, all but one of them with less than 80 %, and 28 of these transcripts were spoilt. Two of 39 dialect speakers, no recording with music (240), and of the languages read aloud mostly small ones next to a large relative. The lead and the compression limit were set on these.

Then on 818 others:

| | Recordings | Wrong language before | now | Spoilt before | now |
|---|---|---|---|---|---|
| English with an accent | 88 | 22 | 7 | 16 | 3 |
| dialects of English | 50 | 5 | 1 | 3 | 0 |
| talks in five small languages | 31 | 2 | 2 | 0 | 0 |
| sentences read aloud, 48 languages | 485 | 47 | 47 | 22 | 22 |
| two languages (neither of them) | 84 | 3 | 3 | | |
| music before or under the speech | 80 | 1 | 1 | 1 | 1 |
| all | 818 | 80 | 61 | 42 | 26 |

No right language became a wrong one.

The goal set beforehand, to mend at least half of the spoilt transcripts, was missed: 16 of 42. It goes in all the same, because doing no harm counts for more here: the limits that keep a right language from becoming a wrong one (see below) also hold back five changes, four of which were right, and without them it was 21. It helps people who speak English with an accent (13 of 16) or in a dialect (3 of 3). It does not help with the languages read aloud, mostly small ones (0 of 22).

A talk of 3:07 min that was heard as Welsh in every window is English now. (Whisper's paper says that most of its 9,000 hours of Welsh to translate were English.)

What it costs, with nothing else running: 4.5 to 4.8 s where the model is loaded for four runs, 3.7 to 6.8 s where it is loaded for one, nothing where only one language is possible. Only below 80 %: 6 of 204 recordings in large languages read aloud, but 41 of 66 with an accent whose language was right anyway.

## Two faults of the first version

Its limits were the lead and the compression only, and any language learnt from over 100 hours could take over. On the 818 recordings that looked better (21 spoilt instead of 26), but all of them held speech, and none a language as small as Breton.

- Noises. Over a sound without words Whisper always has a language in which it invents best: of 30 noises that the voice check takes for speech, 14 got another language, and 29 then had a text, often the credits of Russian, French or German subtitles, where 18 had one before. `no_speech_prob` does not depend on the language; of 229 recordings of speech one was above 0.7. With the limit, one of the 30 changes. On 62 other noises and 48 pieces with singing: none.
- Small languages (found in the review). In a language that it learnt little of, Whisper repeats itself, and then any other text was better: Breton became French, Khmer became Thai, with sentences that look real. Of 261 recordings in 57 such languages, 86 were right before, and 10 of these became wrong. The texts that took over rightly from an accent were rated -0.14 to -0.50, those that took the place of a right language -0.47 to -1.22. With -0.45 as the limit, 34 of 37 right changes stay, and none of the 10 wrong ones.
- Tamil. On 259 other recordings Kannada became Tamil once, with a good rating. So 576 sentences in 24 languages next to a large relative were measured: Tamil took over 11 times, from Telugu, Malayalam and Kannada, and never rightly; no other language did. Whisper learnt it from 136 hours. Hence the limit of 150 hours, and without Tamil none of 285 right ones became wrong.
- Confirmed with these limits on 428 recordings not used before, of 37 small languages: 1 of the 184 right ones became wrong (Norwegian as Swedish), without the limits 12.

## Open

- Close relatives stay mixed up where the sound says so: Galician as Spanish, Urdu as Hindi, Serbian as Bosnian, Icelandic as Norwegian, Tamil as Kannada. Whisper learnt too little of them for its rating to tell.
- Above 80 % nothing is checked. 4 of the 251 speakers with an accent were wrong there (84 to 90 %). Asking the text there too would have mended none of the recordings in the first set.
- Two languages in one recording: one of them is still taken for all of it, and the check for missed speech looks for the other. That one asks the sound only.
- Measured with the model `small` on Linux only. How often larger models are wrong, and whether the limits fit them, was not measured.
