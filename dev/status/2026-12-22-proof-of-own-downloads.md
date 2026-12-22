# 2026-12-22, proof of own downloads

Corrects the note `2026-12-21-cleanup-of-own-files.md`: its rules still let the cleanup delete the user's files in three cases, reproduced with a real start of the server on Linux and files three days old.

- The default cache folder, or its `videos` folder, is a link to a folder of the user's: every file in it was deleted, because everything in the default folder counted as a download.
- An empty `party-2024.mp4.lock` of another program next to the user's `party-2024.mp4`: both were deleted, because an empty lock file with a name like ours counted as the sign of a download.
- A folder of the user's whose name starts with `.download-` was deleted with everything in it.

Now only a proof counts. `_write_proof` puts it into the video's lock file (JSON: made by reel-lens-mcp, folder, name, and for a finished video its size and time), once when the download starts and again before the finished file moves into the cache; a work folder has it in `.reel-lens`. `own_files` takes a video only when the proof is for this place, belongs to this lock file and still describes the file: a regular file, same size, same time to 2 s (FAT). A damaged, copied or missing proof means the file stays.

- The lock file is written through the handle that holds the lock (`file_lock` now gives it to the block), because Windows lets no other handle read or write the locked byte. A lock file that is a link or holds something else is never written to.
- Downloads of versions before 0.5.2 have no proof and stay, also in the default cache folder. The log names those with an empty lock file (0.5.0 and 0.5.1) once per server.
- Tests: the three cases above, and a real download whose proof was copied to another name or folder, whose file was replaced (other size, or same size at another time), became a link, or whose proof is damaged, incomplete, empty, behind a link or points outside the folder. 20 deliberate errors in the new code, all caught after six of the tests were added for them. The new tests also pass with a Windows Python 3.13 under Wine, except the ones that need a file copy or links, which Wine lacks. `test_cleanup_removes_only_old_videos` no longer uses files without a proof in the default folder: that they were deleted was the fault.
- Rejected: a hash of the whole video as proof, because the cleanup runs at the start of the server and would read up to 500 MB per old video.

## Open

- A user's file with exactly the name of a download (`Youtube-<id>.mp4`) can still be replaced when the same video is merged into that name. It would hold the same video.
- Not tested: a FAT or network drive. Windows only in CI.
