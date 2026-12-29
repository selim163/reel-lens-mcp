# 2026-12-23, paths with dots

What changed: `watch_file` and `frames_at` also judge a path with its `..` folded away before they look at it (`server._local_video`). Until now they judged the text and pathlib's reading of it. This is a second safeguard, not a fault anyone could have met.

- Why: once stat has found the file, `Path.resolve()` folds the `..` away and asks Windows about the result. Before Python 3.13 `\x\..\??\UNC\server\...` becomes the NT path `\??\UNC\server\...` there; from 3.13 on the drive is put in front of it, and it stays local. Measured with the `ntpath` of 3.11.18, 3.12.3, 3.13.18 and 3.14.6 on Linux, with a stand-in for the `nt` module that only notes the path it is asked about.
- No such file can be found on a Windows disk: Windows reads the unfolded text as `C:\??\UNC\...`, and `?` is not allowed in names there. So `resolve()` is never reached. That comes from Windows' documentation and is not measured.
- Tests: two spellings of such a path with a file that is made to exist (both fail without the change), and `~/clip.mp4` for both tools when the home folder is a share. That was refused before too, but no test held it: with only the text judged, all others passed.
- The new check would also cover the one of pathlib's reading. That one stays, because it judges exactly what stat gets.
- Not tested: on Windows itself.
