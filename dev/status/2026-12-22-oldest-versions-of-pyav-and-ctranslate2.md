# 2026-12-22, oldest versions of PyAV and CTranslate2

- `av>=17.1` instead of 14.1, and `ctranslate2>=4.8.2`, which had no floor of its own, because faster-whisper brings it. New installations get newer ones already; the floors are for an environment that holds older ones.
- PyAV before 17.1 can damage memory when a file is opened with options for its streams. reel-lens passes none, so this is a precaution. CTranslate2 4.8.1 fixed a fault in loading models; 4.8.2 is the version after it.
- Checked: `scripts/check_python_support.py` finds wheels of both for every Python and system the README names, also for Intel Macs and Windows on ARM. The whole suite passes with exactly these versions on Python 3.11.
- One row of its table changed: on macOS 13 with Apple silicon, which the README doesn't support, PyAV had to be built from source before and no version from 17.1 on has a wheel. The table and the two tests that quote it say so.
