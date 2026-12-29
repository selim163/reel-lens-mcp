# 2026-12-22, work folders keep their proof until the end

Found by the reviewer of the ffmpeg deadline: a file in a download's work folder that another program holds open cannot be deleted on Windows. `shutil.rmtree` took everything else, also `.reel-lens`, the proof that the folder is ours, which NTFS lists first. Without it no later cleanup touched the folder, although the log said so. In 0.5.2 too, there only when another program has the file open at that moment. Only partial downloads of reel-lens's own stayed behind, nothing of the user's was at risk.

- `delete_work_folder` deletes the proof last, and only when nothing else is left. The next cleanup then takes the rest. It is used at the end of a download, by the cleanup and by `--clear-cache`; all three lost the proof before.
- The reviewer proposed to write the proof again after the deletion. Not taken. Tried: the cleanup and `--clear-cache` would still lose it, a server killed during the deletion too, and where a link has taken the folder's place, the file was written into the folder it leads to. Not tried, but likely: a full disk would not take it.
- The cleanup still deletes only what `new_work_folder` made: no other code writes a proof for a folder, so what it may delete cannot grow. A link or junction in place of the folder is left alone, one inside it goes without what it leads to.
- Tests: `test_work_folder.py`, 24; 12 of them fail on the code before. 13 deliberate errors, 12 caught; the last one, the check for junctions, only shows on Windows. With a Windows Python 3.13 under Wine, where the file is really open, 18 pass; Wine cannot make junctions, so the 6 tests with one have not run yet.
- Not tested: real Windows and macOS.
- Open: after such a failure `--clear-cache` counts the folder as a running download for an hour, because deleting in it makes it look new.
