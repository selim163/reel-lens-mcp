# 2026-12-29, one decoder where memory is short

In the pull request's third CI run 35 jobs were green and four on Windows red. On Windows on ARM Python crashed ("access violation") while two threads opened a video and a third converted a picture; the other three were faults of tests. What made it crash is not known. Looking for it showed that several decoders, new in this release, crash or hang where the memory runs out, and one hardly does.

## Changed

- Several decoders read a video at a time only where 3 GB of memory are free: 1 GB for them (`frames.DECODERS_BYTES`) and the 2 GB that stay for other programs, as with Whisper (`streams.room_for`). The server looks when it starts the process that reads the file (under 1 ms) and else tells the process to take one, for the sheets of long videos too. Where Windows or Linux doesn't say what is free, it is one. macOS never says so, but it makes room instead of refusing memory: there a quarter of all the memory counts as free, as with Whisper, so it is several from 4 GB on.
- When the process crashes while it looks for scenes or makes stills or sheets, a new one does that job once more with one decoder (`reader._ask_twice`). Both have the time and memory of one, and it happens once for a file as long as the server runs. If the second crashes too, the message says that the process crashed and that free memory can help. The jobs that never had more than one decoder (`probe`, the sound, `read_through`, `data_ends`, `find_gap`) are not done again: it would be the same once more.
- Where no such process starts at all, the server reads the file itself, now with one decoder: a crash there ends the server.
- Where the computer allows no more threads, `streams.in_order` and the sheets go on with those that run, or with none. It was an error, and the threads that ran had their files closed under them.
- The sheets take two decoders in 8K instead of four (`sheets.THREADS_PIXELS`).
- Tests:
  - `test_a_call_that_took_too_long_says_where_it_was`: its helper didn't wait for the thread that was still writing down the place.
  - `test_pictures_on_the_way_that_nobody_sees_are_left_out`: x264 with its usual rate control now and then writes another file from the same pictures, and in MPEG-PS few pictures of a small video have a time, so another one was the right answer. With a fixed quality it is the same file every time.
  - `test_one_read_that_times_out_does_not_stop_a_download_above_the_progress_rule`: once in 13 runs on Windows on ARM the download was stopped. The test's site now also notices when the process that downloads asks late for the rest, and such a try is made again, at most twice, as for the other hold-ups.
  - `test_the_system_limits_the_process_too`: on Linux the limit is set once the program runs. On a busy computer the test's program that starts Python had started it before, so it had none. Python there never comes through such a program, only on Windows, where nothing runs before the limit is set. The test's program waits for its limit now.
  - `test_a_site_that_drips_does_not_hold_the_call` gives nine calls at once the time of 18 plain downloads instead of nine. That is more than the 4 s of before only where one takes longer than 0.2 s.

## Measured

- Memory for scenes and stills on top of what the process has at its start, in 1080p with four decoders on 4 cores: 140 MB (VP9) to 370 MB (10-bit HEVC and AV1), 680 MB with 16 reference frames in 10 bits. With the threads of 16 cores up to 970 MB (AV1). With one decoder 100 to 230 MB. Sheets: 1080p 0.2 GB, 4K in 10 bits 1.1 GB, 8K 3.3 GB with four decoders and 1.6 GB with two, for as many pictures.
- Processes that had only 1 to 84 MB left after their first video, stills, before this change (Windows in GitHub's CI):

| | processes | crashes | hangs |
|---|---|---|---|
| Windows x64, several decoders | 1068 | 55 | 20 |
| Windows x64, one | 1068 | 4 | 0 |
| Windows on ARM, several | 969 | 42 | 17 |
| Windows on ARM, one | 968 | 3 | 0 |

- The same on Linux, a quarter of them sheets: several 25 of 50 crashed or hung, one 0 of 50, as many as `room_for` says 0 of 50. Sheets only: 17, 0 and 0 of 73 in small videos, and 9 of 59, 0 and 0 of 58 in 1080p with 10 to 600 MB left.
- With enough memory nothing crashed either way: 13 runs of the whole suite on Windows on ARM, never with less than 11 GB free, and about 61,000 rounds of stills with several decoders.
- What one decoder costs: 0.1 s for a video of 8 s, 0.3 s for 27 s, 1.3 s for a minute. For 10 minutes the overview takes its 4 s either way, with about a quarter fewer pictures on the sheets of a video of 18 minutes.
- Each new test fails without its change: 28 faults put in by hand.

## Not tested

- The new rule on Windows with little memory. There the process now does what was measured as "one" above. Sheets with little memory were not measured on Windows at all.
- Less than 3 GB free on macOS.

## Open

- The cause of the crash on Windows on ARM. Only its consequence is dealt with: the job is done once more.
- With nearly no memory left, a new thread that gets none while it starts can hold up the one that started it for good (`Thread.start` of CPython). With several decoders such a job ends only at its time limit, for stills after 4 minutes. It needs the memory to run out within the job, after 3 GB were free at its start.
