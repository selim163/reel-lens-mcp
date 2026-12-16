# 2026-12-12, per-file thread lock lifetime

- The in-process table in `locks.py` holds weak references. Holders and waiters retain the same lock while they need it. The tests check collection after normal and interrupted use and leave the on-disk files to the existing cleanup.
