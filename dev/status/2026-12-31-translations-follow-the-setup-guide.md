# 2026-12-31, translations follow the setup guide

Written by an automated session.

## What changed

- The 19 translated READMEs follow the 17 places where the setup guide changed the English README (from `c5aa577` to `75c5ef9`): what works and what is not tested, how set-up goes, what reel-lens sends to whom, and the licences.
- In each translation 16 lines change and one line is new (the note under the example dialogue). The earlier corrections stay in every part of those lines that the English did not change.
- A second session's re-check found six places that said something else than the English (the licence sentence in Japanese, Turkish and Korean, "should work" in Vietnamese, "known to" in Brazilian Portuguese, who asks PyPI in Hindi); they are corrected, with one phrase each in Japanese and Korean.

## Measured

- A script compared each place in each language with the English line: numbers, product and licence names, code spans and links. What still differs is how a language writes it: decimal commas, numbers in words, the local name for Microsoft or for processor.
- Arabic and Urdu lines rendered in Chromium with `dir="auto"` read in the right order.
- The whole suite (`scripts/ci_tests.py`) on Linux: 5446 passed, 19 skipped. 59 kinds of `DeprecationWarning`, none new, none from `src/`.

## Not tested

- No native speaker has read the new text.
- Not looked at on GitHub itself.

## Open

- Four small optional wording fixes (Turkish, Indonesian, Filipino, Brazilian Portuguese) wait for a later change.
- On the Arabic and Urdu pages, code with punctuation at its edge (`--network`, `.pem`, `/mcp__reel-lens__bug_report`) shows the punctuation at the other end, as on `main` already.
