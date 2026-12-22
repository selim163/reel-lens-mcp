# 2026-12-21, cleanup of own files

- Found while writing a command that empties the cache: `cleanup_videos` deleted every file in `<cache>/videos` older than `REEL_LENS_KEEP_HOURS`. On Windows `videos` and `Videos` are the same folder, so with `REEL_LENS_CACHE` set to the user's profile or a drive, a start of the server deleted the user's own videos there (top level only, not subfolders). Reproduced with the Windows Python 3.13 under Wine: a file `Hochzeit 2019.mp4` in `C:\users\root\...\Videos` was gone after one cleanup. All versions from 0.1.0 on have it.
- Now `own_files` names what is reel-lens's: work folders, lock files and the video a lock file names (or its merged `.mp4`), which every download has left since 0.5.0. A lock file counts only when it is empty and named like a download, so `Cargo.lock` or `flake.lock` and the files next to them stay. In the default cache folder everything in `videos` counts, as before; a folder that `REEL_LENS_CACHE` names does not become ours by being called `reel-lens`. A lock file is removed together with its video, not before it, because it marks the video.
- Rejected: matching file names (`<extractor>-<id>.<ext>`), because `Urlaub-2019.mp4` fits that too; a marker file in the folder, because existing folders have none.
- `test_cleanup_removes_only_old_videos` now uses the default cache folder, because its files have no lock file; what it checks is unchanged.
- The Whisper models and transcripts were never deleted by age.
- Not tested: real Windows (CI runs these tests there).
