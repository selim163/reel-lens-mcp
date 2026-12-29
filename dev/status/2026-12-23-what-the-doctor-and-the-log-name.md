# 2026-12-23, what the doctor, the log and the report name

Three small points of the function review of the joint state (f305ebd, points H4, H6 and H7).

- Report: when the time to look at pictures is over before the first second of a video, as with a large 4K file, it no longer says that the frames were picked where the picture changes, only that they are evenly spaced and that a short moment can be missing (`server._frame_times`). From 16 minutes on a video is looked at in steps of more than a second; there the report names both parts, "Up to 13:17, only pictures up to 3 s apart were compared. From 13:17 on, the pictures were not compared and the frames are evenly spaced" (`frames.CoarseRest.before`; a screen recording of 40 minutes with one keyframe).
- Log: the model that recognises sounds is no longer called the Whisper model when it can't be loaded, can't be saved or another call is busy with it, and then nothing is said about the transcript, which goes on without it.
- `--doctor` has two more lines. `links` starts the process that opens links, has it do nothing and says how much memory it may take: `fail` when no link could be opened, with the reason a link would give, `warn` when the system doesn't say how much memory it takes. Until now the doctor called everything fine there, because the server itself answers. When Python writes something else at its start or the system ends the process, the line says so and the other lines still come. `sounds` says whether that model is there and whether onnxruntime loads. Together they take about 0.3 s.

Not tested: the `links` line on a real Mac and on Windows; its tests run there in CI.
