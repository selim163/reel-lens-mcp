"""Throwaway: a second process that notes whenever this machine kept it waiting, to tell a machine that
stood still from a Python process that did. Prints the wall-clock time and the seconds of every hold-up."""

import sys
import time

every = 0.02
while True:
    due = time.perf_counter() + every
    time.sleep(every)
    late = time.perf_counter() - due
    if late > 0.2:
        print(f"outside hold-up: wall {time.time():.3f}, {late:.3f} s", flush=True)
        sys.stdout.flush()
