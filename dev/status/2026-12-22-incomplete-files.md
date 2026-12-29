# 2026-12-22, incomplete files

## What changed

- `cut_short.py` (new): `data_ends` looks for packets near the length a file states. Only without any there it searches for the real end, by halving and then reading on. `shortened` also compares with the length the site gives.
- `watch_video` and `watch_file` then work with the real length (frames, transcript) and the report has one sentence more. `frames_at` already names moments without a picture.
- `load_audio` keeps what it has when a read error ends the file early; only without any sound it is still an error.

## Measured (4 CPU cores, Linux, a clip of 120 s cut to 97, 90, 50 and 10 % of its bytes)

- MP4, fragmented MP4, MKV (also with a late clock), WebM, FLV, FLAC: the end found to within a second, in 3 to 90 ms. WMV at 97 % only: below that FFmpeg reports the shorter length itself.
- Whole files of 13 kinds: no false alarm, 0 to 34 ms.
- AVI, WAV, MPEG-TS, MPEG-PS and Ogg: FFmpeg reports the length of what is there, so nothing tells that more is missing. MP3: its length may be an estimate, so it is left out.
- A missing part of under 3 s or 3 % is not named: tracks seldom end together.

## Open

- A gap in the middle (a lost piece of an HLS stream, a run of damaged packets) is still not named.
- AVI and WAV do state a length in their header, which FFmpeg replaces. Reading it would take a parser of our own.
