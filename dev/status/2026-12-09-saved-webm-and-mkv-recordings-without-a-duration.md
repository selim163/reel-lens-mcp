# 2026-12-09, saved WebM and MKV recordings without a duration

- When neither the container nor its tracks give a duration, `probe` checks packet times on the first video track that is not cover art, relative to its start. It uses the latest packet end, or the timestamp when that packet has no duration. The scan checks a three-second budget between packets and discards a partial result on timeout or a read error. A blocking read can take longer.
- A generated three-second MKV starting at two seconds reproduced the problem through `frames_at`. Requests for 0.2 and 2.4 seconds collapsed to the first red picture. The regression test requires both red and blue and checks the duration. Another test expires the scan after one packet.
