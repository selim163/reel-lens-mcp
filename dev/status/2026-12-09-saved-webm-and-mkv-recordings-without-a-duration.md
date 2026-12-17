# 2026-12-09, saved WebM and MKV recordings without a duration

- When neither the container nor its tracks give a duration, `probe` checks packet times on the first video track that is not cover art, relative to its start. It uses the latest packet end, or the timestamp when that packet has no duration. The scan checks a three-second budget between packets and discards a partial result on timeout or a read error. A blocking read can take longer.
- A generated three-second MKV starting at two seconds reproduced the problem through `frames_at`. Requests for 0.2 and 2.4 seconds collapsed to the first red picture. The regression test requires both red and blue and checks the duration. Another test expires the scan after one packet.

- Measured: A generated MKV with a two-second start reproduced the missing duration. With B-frames the last packet ended at 3.96 s and the latest presentation ended at 4.00 s. A simulated read error after one packet returned zero instead of a partial duration. All six cases passed, including cover-first and cover-only tracks with the media open options forwarded. The independent review saw four frames instead of one from an eight-second WebM in `watch_file`.
- Not tested: Real Chrome or Firefox MediaRecorder files or large files on a cold disk.
- Open: Each `frames_at` call scans the file again when duration is missing. The three-second deadline is checked between packets and cannot interrupt a blocking read.
