# 2026-12-23, one process on Windows

On Windows python.exe of a virtual environment is a small program that starts the real Python and waits for it. uvx, the Claude Desktop extension and pip in an environment all have one. So each process of `helper.py` was two there: 4 for a file with a transcript, 12 for a link (counted on Linux and doubled, not on Windows).

## What changed

- `helper._python` starts the real Python at once, the program the server itself runs in (`sys._base_executable`). The variable `__PYVENV_LAUNCHER__` tells it to which environment it belongs, as the small program would. `multiprocessing` in Python's own library does the same.
- Where the real Python, python.exe of the environment or its `pyvenv.cfg` is missing, the small one is started as before. The real one alone would look for reel-lens elsewhere, and could find another version.
- Linux and macOS start what they started before.

## The limits, the end and the search paths

- The real Python is now the process Windows creates stopped, puts into the job and lets go. Before, that was the small one, and the real one came into the job as its child. Memory limit and end work on the job in both cases. `limits.Program.inner`, the number a process tells, stays: ffmpeg from PATH can still be a small starter.
- Through the small program and without it, a process has the same `sys.executable`, `sys.prefix`, `sys.base_prefix`, `sys.path`, flags (`-P` among them), environment variables and working folder. Python takes the variable out of the environment itself, so ffmpeg and Deno don't see it. Checked with Python's own small program and with the one of uv 0.13.13, which uvx puts there for a Python it manages.

## Checked

All for Windows with the Windows build of Python 3.13.14 under Wine 9, not on Windows.

- Members of the job of one process: three before, two now, one of them Wine's console host.
- Time to start Python alone, 16 times each in turn: 159 ms through uv's small program, 110 without it (135 and 113 with Python's own). For a process of `helper.py`, from the start to its first answer: 737 and 698 ms, most of it its imports. The function review had measured 311 and 146 ms for Python alone.
- `test_helper.py` and `test_limits.py` in an environment as uvx makes it: 123 passed and 5 failed, all five because Wine neither limits the memory of a job nor remembers what a process has held at most. Before it was one more: uv's small program changed an argument that is not valid Unicode, and now it arrives as it is. A file with such a name should open now (concluded from that, not tried).
- When Windows takes a process into no job and it never says a word, nothing is left after its end, before and now.
- 10 deliberate faults, one at a time: each one turned a test red, on Linux as well.
- Linux, whole suite: 4580 passed, 18 skipped, none red.

## Open

- Real Windows. `test_in_a_virtual_environment_one_process_starts_and_not_two` makes a virtual environment and starts a process in it, so it shows in CI, whose tests otherwise run without one. The job `fresh-install` starts the documented uvx command.
- The memory limit of a job can't be tried under Wine.
