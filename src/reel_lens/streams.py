"""Lets Whisper hear several parts of a recording at a time, each on one thread, instead of one on four.

CTranslate2 uses four threads for one run and keeps only about half of them busy, because they wait for each other after
every small step. When another program needs a core, all of them wait for the one that lost it. Runs with a thread each
wait for nobody. Measured in December 2026, see dev/status.
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable, Iterable, Iterator
from typing import TypeVar

from . import long_audio

THREADS = 4  # for all runs together: as many as CTranslate2 takes for one, so that the computer stays as usable as before
# Of the free memory that much stays for other programs, which may still grow. One of them may be a second reel-lens, as
# Claude Desktop starts two: when both begin at the same moment, each sees the same free memory and takes its share of it.
OTHERS_BYTES = 2 * 1024**3

Part = TypeVar("Part")
Item = TypeVar("Item")


def cores() -> int:
    """The processor cores this process may use, or fewer if the user limits the threads of such libraries."""
    try:
        usable = len(os.sched_getaffinity(0))
    except AttributeError:  # Windows, macOS
        usable = os.cpu_count() or 1
    limit = os.environ.get("OMP_NUM_THREADS", "")
    return min(usable, int(limit)) if limit.isdecimal() and int(limit) else usable


def _free() -> int | None:
    """The memory programs can still get, in bytes, or None where the computer does not say."""
    from . import doctor  # not at the start of the server: it needs a moment

    if sys.platform == "win32":
        has = doctor.windows_memory()
        return has and has[1]
    return long_audio.free_memory(swap=False)


def _room(free: int | None) -> int:
    """Of the free memory, what all runs together may take, in bytes."""
    from . import doctor

    if free is None:  # macOS makes room by itself and does not say how much: a quarter of all the memory
        return (doctor._memory() or 0) // 4
    return free - OTHERS_BYTES


def room_for(size: int) -> bool:
    """Whether there are `size` bytes for work that crashes without them. Only macOS need not say what is free: it makes
    room for a program instead of refusing it memory."""
    free = _free()
    return (free is not None or sys.platform == "darwin") and _room(free) >= size


def how_many(model_bytes: int, loaded: bool) -> int:
    """For how many runs the processor and the memory are enough: 4, 2 or 1. `model_bytes`: the size of the model's file,
    0 if nobody knows it.

    With the model small, whose file has 484 MB, two runs took up to 650 MB more than one, and four up to 1 GB more. So the
    size of the file for each is about right, for other models as well: both grow with the width and the number of the
    layers."""
    if not model_bytes:
        return 1
    room = _room(_free()) - long_audio.SHORT_BYTES - (0 if loaded else model_bytes)
    possible = min(cores(), 1 + room // model_bytes)
    return next((runs for runs in (4, 2) if runs <= possible), 1)


def at_once(each: int) -> int:
    """How many pieces of other work may go on at a time, on a thread each, where one takes `each` bytes of memory."""
    return max(min(cores(), THREADS, _room(_free()) // each), 1)


def threads(runs: int) -> int:
    """For each of the runs."""
    return min(cores(), THREADS) // runs


def in_order(parts: Iterable[Part], hear: Callable[[Part], Iterable[Item]], count: int) -> Iterator[Item]:
    """What hear(part) gives for each part, in the order of the parts, while `count` of them are heard at a time.

    An item comes as soon as everything before it is there. After an error in one part, those before it are still heard to
    their end, and then it is raised. Close the iterator when you stop early: it waits for the threads to end, at most
    until they have their next item. With a count of 1 there is no thread, and nothing begins before it is asked for. Where
    the computer has no room for all threads, there are fewer."""
    if count < 2:
        for part in parts:
            yield from hear(part)
        return
    changed = threading.Condition()
    taking = threading.Lock()  # not `changed`: finding the next part takes a moment
    waiting = iter(parts)
    heard: list[list[Item]] = []  # by part, without what was given on already
    complete: list[bool] = []
    end = sys.maxsize  # the first part that does not exist, or that failed: then with an error
    error: BaseException | None = None

    def ends(number: int, why: BaseException | None = None) -> None:
        nonlocal end, error
        with changed:
            if number < end:
                end, error = number, why
            changed.notify()

    def take() -> tuple[int, Part] | None:
        with taking:
            number = len(heard)
            if number >= end:
                return None
            try:
                part = next(waiting)
            except StopIteration:
                return ends(number)
            except BaseException as exc:
                return ends(number, exc)
            with changed:
                heard.append([])
                complete.append(False)
            return number, part

    def work() -> None:
        while (taken := take()) is not None:
            number, part = taken
            try:
                for item in hear(part):
                    with changed:
                        if number >= end:
                            return
                        heard[number].append(item)
                        changed.notify()
            except BaseException as exc:
                return ends(number, exc)
            with changed:
                complete[number] = True
                changed.notify()

    threads: list[threading.Thread] = []
    try:
        for n in range(count):
            thread = threading.Thread(target=work, name=f"reel-lens stream {n + 1}", daemon=True)
            try:
                thread.start()
            except RuntimeError:  # no memory for it, or no more allowed
                break
            threads.append(thread)
        if not threads:
            for part in waiting:
                yield from hear(part)
            return
        number = 0
        while True:
            with changed:
                changed.wait_for(lambda: number >= end or (number < len(heard) and (heard[number] or complete[number])))
                if number >= end:
                    break
                new, heard[number] = heard[number], []
                if complete[number]:
                    number += 1
            yield from new
        if error is not None:
            raise error
    finally:
        ends(-1)
        for thread in threads:
            thread.join()
