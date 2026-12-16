"""Throwaway pytest plugin: a timeline of every reel_lens.download.download() call.

Load with `-p probe_timeline` (this folder on PYTHONPATH). Writes one JSON line per call to PROBE_OUT
and, at the end of the session, the calls with a slow phase and every time the process stood still.
Nothing here changes what the code under test does; it only takes times around it.
"""

from __future__ import annotations

import faulthandler
import functools
import gc
import json
import os
import shutil
import threading
import time

OUT = os.environ.get("PROBE_OUT", "probe.jsonl")
DUMPS = open(OUT + ".stacks.txt", "a", encoding="utf-8")  # every thread's stack while a call runs long
clock = time.perf_counter
_sleep = time.sleep
_local = threading.local()
_write = threading.Lock()
_t0 = clock()
stalls: list[tuple[float, float]] = []  # (when it ended, how long) for every hold-up of this process over 0.2 s
collections: list[tuple[float, float, int]] = []  # (start, seconds, generation) of every collection over 0.1 s
records: list[dict] = []


def mark(name: str) -> None:
    timeline = getattr(_local, "timeline", None)
    if timeline is not None:
        timeline.append((name, clock()))


def note(key: str, value: float) -> None:
    """Keep the largest value of key for this call."""
    most = getattr(_local, "most", None)
    if most is not None and value > most.get(key, 0.0):
        most[key] = value


def count(key: str) -> None:
    counts = getattr(_local, "counts", None)
    if counts is not None:
        counts[key] = counts.get(key, 0) + 1


def around(name: str, func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        mark(f"{name}>")
        try:
            return func(*args, **kwargs)
        finally:
            mark(f"<{name}")

    return wrapper


def watch() -> None:
    every = 0.02
    while True:
        due = clock() + every
        _sleep(every)
        late = clock() - due
        if late > 0.2:
            stalls.append((round(clock() - _t0, 3), round(late, 3), round(time.time(), 3)))


_gc_started: dict[int, float] = {}


def on_gc(phase: str, info: dict) -> None:
    me = threading.get_ident()
    if phase == "start":
        _gc_started[me] = clock()
        if info["generation"] == 2:
            mark("gc2>")
    else:
        began = _gc_started.pop(me, None)
        if info["generation"] == 2:
            mark("<gc2")
        if began is not None and clock() - began > 0.1:
            collections.append((round(began - _t0, 3), round(clock() - began, 3), info["generation"]))


def flush(timeline: list, most: dict, counts: dict) -> None:
    start = timeline[0][1]
    record = {
        "test": os.environ.get("PYTEST_CURRENT_TEST", "?"),
        "at": round(start - _t0, 3),
        "wall": round(time.time() - (clock() - start), 3),
        "total": round(timeline[-1][1] - start, 3),
        "events": [(name, round(at - start, 3)) for name, at in timeline],
        "most": {k: round(v, 3) for k, v in most.items()},
        "counts": counts,
    }
    with _write:
        records.append(record)
        with open(OUT, "a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")


def pytest_configure(config) -> None:
    import yt_dlp

    import reel_lens.download as dl

    threading.Thread(target=watch, daemon=True, name="probe-watch").start()
    gc.callbacks.append(on_gc)

    plain_download = dl.download

    @functools.wraps(plain_download)
    def download(url, settings):
        _local.timeline, _local.most, _local.counts = [("enter", clock())], {}, {}
        _local.last_progress = None
        # Longer than any call of this kind should run: then every thread's stack goes to the file, again and again.
        long = dl.DOWNLOAD_DEADLINE_S + 1.0 if dl.DOWNLOAD_DEADLINE_S < 10 else 7.0
        DUMPS.write(f"\n=== {os.environ.get('PYTEST_CURRENT_TEST', '?')} at {clock() - _t0:.3f}, stacks every {long:g} s\n")
        DUMPS.flush()
        faulthandler.dump_traceback_later(long, repeat=True, file=DUMPS)
        try:
            return plain_download(url, settings)
        finally:
            faulthandler.cancel_dump_traceback_later()
            timeline, most, counts = _local.timeline, _local.most, _local.counts
            _local.timeline = _local.most = _local.counts = None
            timeline.append(("exit", clock()))
            flush(timeline, most, counts)

    dl.download = download
    for name in ("prepare_download_folder", "build_options", "remove_work_folder", "_drop_frames", "keep"):
        setattr(dl, name, around(name, getattr(dl, name)))
    shutil.rmtree = around("rmtree", shutil.rmtree)

    plain_start, plain_progress, plain_pause, plain_stop = (
        dl.Budget.start,
        dl.Budget.progress,
        dl.Budget.retry_pause,
        dl.Budget._stop,
    )

    def start(self):
        mark("budget.start")
        return plain_start(self)

    def progress(self, status):
        now, last = clock(), getattr(_local, "last_progress", None)
        if last is None:
            mark("first progress")
        else:
            note("gap between progress calls", now - last)
        _local.last_progress = now
        count("progress")
        return plain_progress(self, status)

    def retry_pause(self, n=0):
        mark(f"retry_pause({n})>")
        try:
            pause = plain_pause(self, n)
        except BaseException:
            mark("<retry_pause raised")
            raise
        mark(f"<retry_pause = {pause:.3f}")
        return pause

    def stop(self, why):
        mark(f"stop {why}")
        return plain_stop(self, why)

    dl.Budget.start, dl.Budget.progress, dl.Budget.retry_pause, dl.Budget._stop = start, progress, retry_pause, stop

    ydl = yt_dlp.YoutubeDL
    for name in ("__init__", "extract_info", "process_ie_result", "close", "urlopen"):
        setattr(ydl, name, around(f"ydl.{name}", getattr(ydl, name)))

    import http.client
    import socket
    import ssl

    import yt_dlp.networking._helper as helper
    import yt_dlp.networking._requests as by_requests

    socket.socket.connect = around("connect", socket.socket.connect)
    socket.getaddrinfo = around("getaddrinfo", socket.getaddrinfo)
    ssl.SSLContext.load_verify_locations = around("load_verify_locations", ssl.SSLContext.load_verify_locations)
    helper.make_ssl_context = around("make_ssl_context", helper.make_ssl_context)
    http.client.HTTPConnection.getresponse = around("getresponse", http.client.HTTPConnection.getresponse)
    http.client.HTTPConnection.endheaders = around("endheaders", http.client.HTTPConnection.endheaders)
    by_requests.RequestsRH._create_instance = around("session", by_requests.RequestsRH._create_instance)
    by_requests.RequestsRH._send = around("rh.send", by_requests.RequestsRH._send)

    plain_wrap = dl.read_as_it_arrives

    def read_as_it_arrives(response):
        response = plain_wrap(response)
        fp = getattr(response, "fp", None)
        read = getattr(fp, "read", None)
        if read is None:
            return response

        def timed(*args, **kwargs):
            began = clock()
            try:
                return read(*args, **kwargs)
            finally:
                note("read", clock() - began)
                count("reads")

        try:
            fp.read = timed
        except AttributeError:
            pass
        return response

    dl.read_as_it_arrives = read_as_it_arrives

    plain_lock = dl.file_lock

    def file_lock(*args, **kwargs):
        manager = plain_lock(*args, **kwargs)

        class Timed:
            def __enter__(self):
                mark("lock>")
                value = manager.__enter__()
                mark("lock held")
                return value

            def __exit__(self, *exc):
                mark("lock release>")
                try:
                    return manager.__exit__(*exc)
                finally:
                    mark("<lock")

        return Timed()

    dl.file_lock = file_lock


def pytest_terminal_summary(terminalreporter) -> None:
    say = terminalreporter.write_line
    say(f"probe: {len(records)} download() calls, {len(stalls)} hold-ups over 0.2 s, {len(collections)} collections over 0.1 s")
    say(f"probe: hold-ups (end, seconds): {stalls}")
    say(f"probe: collections (start, seconds, generation): {collections}")


@__import__("pytest").hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items) -> None:
    """PROBE_REPEAT=<n>:<word>,<word>: after everything else, run the tests whose name has one of the words n times more."""
    wanted = os.environ.get("PROBE_REPEAT", "")
    if not wanted:
        return
    times, _, words = wanted.partition(":")
    again = [item for item in items if any(word in item.name for word in words.split(","))]
    items.extend(again * int(times))
