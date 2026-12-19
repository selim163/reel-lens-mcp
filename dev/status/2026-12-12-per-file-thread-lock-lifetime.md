# 2026-12-12, per-file thread lock lifetime

- The in-process table in `locks.py` holds weak references. Holders and waiters retain the same lock while they need it. The tests check collection after normal and interrupted use and leave the on-disk files to the existing cleanup.

- Measured: In the independent review, 32 threads acquired 9,600 locks under continuous garbage collection. No holders overlapped, even with OS locking disabled. The table retained zero entries instead of three.
- Not tested: Free-threaded Python or network drives.
- Open: None identified.
