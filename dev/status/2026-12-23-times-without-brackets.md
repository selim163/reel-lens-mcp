# 2026-12-23, times without brackets

## What changed

- A transcript line starts with its time and no longer with square brackets: `0:04 text` instead of `[0:04] text`, and `0:04–0:08 text` before a pause. That holds for Whisper's text and for a site's subtitles, in videos of any length. Nothing else changes: every start and end time stays where it was, and so do `(unsure)` and `(de?)`.

## Measured

The whole answer of `watch_file` (sound only, both versions with the same cached transcript), nine talks of 9 to 44 minutes (5 English, 3 German, 1 Spanish) and one clip of 2 minutes, 1,323 lines. Each new answer is the old one without the brackets, character for character. The tokenizers are those of other or older models, so sizes are approximate:

| Tokenizer | nine talks | each of them | 2 minutes |
|---|---|---|---|
| Qwen | 7.8 % fewer | 6.1 to 9.3 % | 7.1 % |
| Claude 2 | 7.8 % fewer | 5.8 to 9.6 % | 7.7 % |
| GPT-4o | 8.8 % fewer | 6.9 to 10.1 % | 7.7 % |

In characters it is 2 % less: a bracket costs a token of its own next to a digit.

## Tried and not taken

Times take a quarter of a long transcript's tokens. Fewer or shorter ones save more, but accuracy comes first.

- One time about every 10 seconds, with a sentence that asks the AI to count on inside the line: 17 to 19 % fewer tokens. In a test with AI readers (Sonnet 5.6, four talks) the moments told to the user were at most 2 seconds off in 69 % of the cases, with a time per line in 80 %. At most 5 seconds: 94 and 97 %.
- One line per minute, inside it only the seconds (`3:05 so we begin :09 with the first one`): no time is lost, 13.5 to 14.1 % fewer tokens. An AI has to put minute and second together, and a slip there is a whole minute. Not tested with readers, so not taken. The next thing to try once readers of several strengths can be tested.
- End times only before pauses of 2 seconds or more: 1 % more, for 76 of 114 end times less.

## Not tested

- AI readers with exactly this form. The readers of the first version above had times without brackets too, and found all 42 marked passages and the moment of a phrase within 5 seconds in 47 of 48 cases, as the readers of times with brackets did.
