# 2026-12-22, subtitles that fit the sound

Whisper takes minutes for a long video on a CPU, and some videos have subtitles by their uploaders. They stand in for its
transcript now when they say what is spoken. That saves time, not mistakes. Builds on `extras.py`
(`2026-12-22-subtitles-and-preview-images.md`).

## What changed

- `subtitles.py` decides, from 10 minutes on. Whisper listens to 20 s where the subtitles have the least text for the speech, then
  to 20 s with much speech in each third of the video (in 12 parts at most, one per 10 minutes). The subtitles are taken if 85 % of
  the words it hears are in them, in order, on average, 75 % in the worst place, and no place is more than 1.5 s off.
- Before that, without listening: 95 % of all speech has text, every 20 s of speech have at least half of the subtitles' own words
  per second, at most 5 % of the words stand where nobody speaks, and no line has more words than anyone can say. A line stands for
  speech only as long as its words may take, 2 s and 0.6 s a word, however long it stays on screen.
- The first thing that does not fit ends it. Whatever goes wrong, Whisper transcribes the video as before.
- What the comparison skips is not in the transcript: up to 30 characters in square brackets, symbols, invisible characters.
- `transcribe()` takes a function that fetches the subtitles, so a site is asked only when there is something to compare: not for a
  shorter video, not when the call names a language, not when the cache has a transcript. Whisper waits 10 s at most for each of
  the two files (`background.within`), even for a server that sends the headers of its answer one byte at a time.
- The answer names the source, says that a few places were compared and the rest was not, and how to get Whisper's own text:
  `watch_file` with the language. The rest of that text comes from Whisper too.
- The site cuts subtitles after a few words. They are joined to lines as long as Whisper's.

## Decisions

- In doubt Whisper. Many good files are turned down, a missing piece of 10 s is enough. A gap of 5 s passes and is named in the
  answer like the gaps in Whisper's own text.
- From 10 minutes on, not from 3: shorter videos brought a bit more than a third of the time saved, 10 s for a video with
  subtitles, and there Whisper's own text differs less from the speech and is searched for speech it left out.
- The site's automatic captions stay out. Where they fit, they had more mistakes than Whisper's `small` (12.7 % against 10.5 %,
  10 videos). They stay the last resort when a site refuses the sound.
- Short round brackets are compared and kept. An independent review found that sentences cut into short brackets got past the
  comparison, and proposed to leave out both kinds. In the videos below, square ones hold sounds, but round ones hold what somebody
  says in passing: "(that's Return On Investment)", "7(3y - 5)". Left out, those words would be missing without a note.

## Measured

114 videos of 3 to 25 minutes (896 minutes, 11 languages) with subtitles by their uploaders, CC BY, drawn at random from the
dataset YODAS2; none of them was used to choose the rule, which was frozen before. Linux, 4 CPU cores, model already loaded.
Mistakes are words that differ from a third recogniser (Parakeet v3), so they hold its own mistakes too.

| | All 114 | The 30 from 10 minutes on |
|---|---|---|
| Taken | 32 | 9 |
| 20 s windows in which less than half of the words have text | none in 40,711 words | none |
| Mistakes in the subtitles taken, and of `small` there | 8.1 %, 7.3 % (31 videos) | 7.5 %, 6.8 % (8 videos) |
| Seconds until subtitles are turned down | median 4.9, at most 36.5 | median 2.5, at most 34.6 |
| Seconds until they are taken | median 22.7, at most 29.5 | median 24.8, at most 29.5 |
| Time saved, checks and the ones turned down included | 18 % | 24 %, 46 s a video, 167 s for one that is taken |

- The time saved is calculated: Whisper needs 0.23 s for a second of video, from five videos timed alone (59 to 143 s each).
- Four of the 32 differ from the third recogniser more than `small` does by over 3 points, none less by as much. One of the four is a
  machine's text that its uploader saved.
- Comparing round brackets came after this measurement and because of these files, so the table is without it. With it two more of the
  114 fit, both under 10 minutes (their words in brackets counted as missing before), and nothing else changes.
- An independent reviewer's own 50 videos of 3 to 112 minutes: 12 taken, 4 of the 11 over 20 minutes among them, no missing text
  in 205 windows. Of 426 pieces of 20 to 60 s taken out on purpose none went unnoticed.
- The reviewer put 60 s of text from another video into the subtitles: it passed in 5 of 24 tries up to 10 minutes, 5 of 8 up to
  20 and 12 of 16 above. Not in any natural file.
- Three hours of sound (two talks repeated) had their text after 91 s in the reviewer's run.
- A server that sends only headers, byte by byte, kept Whisper from ever starting (nothing after 151 s and 6 calls, reviewer). Now, with
  a real server, the real model and a video of 11 minutes: first text after 26 s, all of it after 150 s. If only the first of two files
  hangs like that, the second is there after 41 s instead of 31 s.
- 44 deliberate faults in the new code are all noticed, some only after a test was added.
- Suite with exactly this code installed: 2872 passed, 11 skipped (Linux, Python 3.13). The three changed test files also pass with the
  oldest versions allowed (Python 3.11).

## Not tested

- Real sites (this environment can't reach them; the subtitles came from the dataset), Windows, macOS, a GPU.
- Mistakes in taken subtitles of videos over 20 minutes.

## Open

- Text of a minute or less from elsewhere, outside the places Whisper hears, often goes unnoticed in long videos. Someone who
  writes it on purpose can get it past the comparison; like all of a video's text it stays inside the fence for untrusted data.
- The site's subtitles and preview images for a failed download (`_from_the_site`) still wait without end for a server that sends
  only headers. `background.within` could end that too.
- Some languages hardly profit: none of 6 Turkish videos, 1 of 10 French and 2 of 12 Spanish ones were taken.
- Someone who speaks two languages in one video may have subtitles in one. Where no place lies in the other part, the text is a
  translation there.
- `CLAUDE.md` and `AGENTS.md` don't list `subtitles.py` yet.
