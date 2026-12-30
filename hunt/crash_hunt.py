"""Look for a crash that showed once on Windows on ARM: two threads in av.open(), one in to_image().

    crash_hunt.py check                         does a crash leave a dump here, does the page heap work?
    crash_hunt.py pictures                      pictures.py with a python whose heap stops a write past a block at once
    crash_hunt.py run <name> <processes> <minutes> [--ways asis,lock,sws1] [--at-once 4] [--page-heap] [--stop 3]

One process runs the first 15 tests of tests/test_sheets.py in their order and under coverage, as in the crash. Every
second process runs under a small debugger (this script), which writes a minidump at the first bad access and at a fast
fail; the others run without, because a debugger changes the timing. Results: one line per crash, a table, results.json.
Standard library only. The dumps stay in the folder of the run; read them with dumps.py.
"""

import argparse
import collections
import ctypes
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
ARM = platform.machine().lower() in ("arm64", "aarch64")
TEST = "tests/test_sheets.py::test_asking_for_a_time_on_a_sheet_gives_the_picture_that_stands_under_it"
CASES = (
    "3-mp4 3-mp4-open-gop 3-mp4-gradual-refresh 3-mp4-one-keyframe 3-mkv 3-mkv-starts-late 3-avi 3-flv 3-nut 3-ts "
    "3-ts-one-keyframe 3-ts-open-gop 3-ts-gradual-refresh 3-ts-clock-wraps-around 3-ps-mpeg2"
).split()
HANGS_S = 180
CRASHES = {0xC0000005: "bad access", 0xC0000409: "fast fail", 0xC0000374: "heap damaged", 0xC00000FD: "stack full",
           0xC000001D: "bad instruction", 0x80000002: "misaligned"}
DUMPING = threading.Lock()  # Windows' dbghelp works for one thread at a time
IFEO = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"


class ExceptionRecord(ctypes.Structure):
    _fields_ = [("code", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("record", ctypes.c_uint64),
                ("address", ctypes.c_uint64), ("number", ctypes.c_uint32), ("_", ctypes.c_uint32),
                ("information", ctypes.c_uint64 * 15)]


class ExceptionInfo(ctypes.Structure):
    _fields_ = [("record", ExceptionRecord), ("first", ctypes.c_uint32), ("_", ctypes.c_uint32)]


class DebugUnion(ctypes.Union):
    _fields_ = [("exception", ExceptionInfo), ("words", ctypes.c_uint64 * 20), ("code", ctypes.c_uint32)]


class DebugEvent(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("pid", ctypes.c_uint32), ("tid", ctypes.c_uint32), ("_", ctypes.c_uint32),
                ("u", DebugUnion)]


class Pointers(ctypes.Structure):
    _fields_ = [("record", ctypes.c_void_p), ("context", ctypes.c_void_p)]


class DumpException(ctypes.Structure):
    _pack_ = 4
    _fields_ = [("tid", ctypes.c_uint32), ("pointers", ctypes.c_void_p), ("client", ctypes.c_int32)]


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = k.OpenThread.restype = k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                              ctypes.c_uint32, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.GetThreadContext.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.WaitForDebugEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.ContinueDebugEvent.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
    return k


def write_dump(k, pid, tid, record, path):
    """A minidump with the stacks of all threads and what they point to. The process stands still meanwhile."""
    size, flags_at, flags = (912, 0, 0x00400007) if ARM else (1232, 0x30, 0x0010000B)
    raw = ctypes.create_string_buffer(size + 16)
    context = (ctypes.addressof(raw) + 15) & ~15  # Windows wants 16 byte alignment
    ctypes.c_uint32.from_address(context + flags_at).value = flags
    process, thread = k.OpenProcess(0x1FFFFF, 0, pid), k.OpenThread(0x1FFFFF, 0, tid)
    if not process or not thread or not k.GetThreadContext(thread, context):
        return f"no context: {ctypes.get_last_error()}"
    kept = ExceptionRecord.from_buffer_copy(record)
    kept.record = 0
    pointers = Pointers(ctypes.addressof(kept), context)
    info = DumpException(tid, ctypes.addressof(pointers), 0)
    file = k.CreateFileW(str(path), 0x40000000, 0, None, 2, 0x80, None)
    dump = ctypes.WinDLL("dbghelp", use_last_error=True).MiniDumpWriteDump
    dump.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32] + [ctypes.c_void_p] * 3
    with DUMPING:
        good = dump(process, pid, file, 0x40 | 0x1000, ctypes.byref(info), None, None)
        error = ctypes.get_last_error()
    for handle in (file, thread, process):
        k.CloseHandle(handle)
    return "written" if good else f"not written: {error & 0xFFFFFFFF:#x}"


def debugged(command, out, environment, dump, seconds):
    """Run a program under this thread as its debugger. Returns (exit code or None if it hung, what happened)."""
    k, notes = _kernel(), []
    environment = dict(environment, _NO_DEBUG_HEAP="1")  # else the heap of a debugged program is another one
    program = subprocess.Popen(command, stdout=out, stderr=out, stdin=subprocess.DEVNULL, env=environment, creationflags=2)
    until, event, dumps, silent = time.monotonic() + seconds, DebugEvent(), 0, 0
    while True:
        if not k.WaitForDebugEvent(ctypes.byref(event), 1000):
            if time.monotonic() > until and program.poll() is None:
                notes.append("hangs")
                program.kill()
                until = math.inf
            silent += program.poll() is not None
            if silent > 30:  # it is gone and Windows says nothing more
                return program.returncode & 0xFFFFFFFF, [*notes, "no end seen by the debugger"]
            continue
        answer = 0x00010002  # go on
        if event.kind == 1:
            info = event.u.exception
            code = info.record.code
            if code not in (0x80000003, 0x4000001F):  # the first break of every debugged program
                answer = 0x80010001  # not handled here
            if code in CRASHES:
                more = [hex(x) for x in info.record.information[: min(info.record.number, 4)]]
                name = Path(f"{dump}-{dumps}.dmp")
                did = write_dump(k, event.pid, event.tid, info.record, name) if dumps < 4 else "enough dumps"
                dumps += 1
                notes.append(f"{'first' if info.first else 'second'} chance {code:#x} ({CRASHES[code]}) in thread "
                             f"{event.tid:#x} at {info.record.address:#x}, details {more}; {name.name} {did}")
        elif event.kind in (3, 6) and event.u.words[0]:
            k.CloseHandle(event.u.words[0])  # the file of a program or library
        ended = event.kind == 5
        code = event.u.code
        k.ContinueDebugEvent(event.pid, event.tid, answer)
        if ended:
            program.wait()
            return (None if "hangs" in notes else code), notes


def plain(command, out, environment, seconds):
    try:
        return subprocess.run(command, stdout=out, stderr=out, stdin=subprocess.DEVNULL, env=environment,
                              timeout=seconds).returncode & 0xFFFFFFFF, []
    except subprocess.TimeoutExpired:
        return None, ["hangs"]


def page_heap():
    """A copy of python.exe under a name of its own with Windows' full page heap: a write past a block stops at once."""
    python = Path(getattr(sys, "_base_executable", sys.executable))
    copy = python.with_name("python-pageheap.exe")
    if not copy.exists():
        shutil.copy2(python, copy)
    for name, value in (("GlobalFlag", "0x02000000"), ("PageHeapFlags", "0x3")):
        subprocess.run(["reg", "add", rf"{IFEO}\{copy.name}", "/v", name, "/t", "REG_DWORD", "/d", value, "/f"],
                       check=True, capture_output=True)
    return str(copy)


def limit(crashes, runs, side):
    """Clopper-Pearson, 95 %, by halving."""
    def tail(p):  # upper: P(X <= crashes); lower: P(X >= crashes)
        terms = range(crashes + 1) if side == "upper" else range(crashes)
        s = sum(math.comb(runs, i) * p**i * (1 - p) ** (runs - i) for i in terms)
        return s if side == "upper" else 1 - s
    if not runs or (side == "lower" and not crashes):
        return 0.0 if side == "lower" else 1.0
    target = 0.05 if not crashes else 0.025
    low, high = 0.0, 1.0
    for _ in range(60):
        p = (low + high) / 2
        if (tail(p) > target) == (side == "upper"):
            low = p
        else:
            high = p
    return low


def check():
    """Fails, and so stops everything else, when a crash would leave no dump. Whether the page heap works goes to the job."""
    folder = Path.cwd() / "crash-hunt" / "check"
    folder.mkdir(parents=True, exist_ok=True)
    # A thread that starts at address 16: a real crash. ctypes.string_at(0) is none, ctypes turns it into an OSError.
    wild = ("import ctypes, faulthandler, time; faulthandler.enable(); k = ctypes.windll.kernel32; "
            "k.CreateThread(None, ctypes.c_size_t(0), ctypes.c_void_p(16), None, 0, None); time.sleep(20)")
    past = ("import ctypes, sys; k = ctypes.windll.kernel32; k.GetProcessHeap.restype = k.HeapAlloc.restype = ctypes.c_void_p; "
            "p = k.HeapAlloc(ctypes.c_void_p(k.GetProcessHeap()), 0, ctypes.c_size_t(4096))\n"
            "try: ctypes.memset(ctypes.c_void_p(p + 4096), 1, 1)\nexcept OSError: sys.exit(7)")
    good, heap = True, []
    try:
        guarded = page_heap()
    except (OSError, subprocess.CalledProcessError) as exc:  # then only the dumps count
        print("no page heap:", exc)
        guarded = sys.executable
    for name, program, code, watched in (
        ("a wild thread", sys.executable, wild, 0xC0000005), ("abort", sys.executable, "import os; os.abort()", 0xC0000409),
        ("a byte past the end, page heap", guarded, past, 0), ("the same without", sys.executable, past, 0)):
        with open(folder / "out.txt", "w") as out:
            command = [program, "-c", code]
            before = len(list(folder.glob("*.dmp")))
            end, notes = (debugged(command, out, dict(os.environ), folder / name.replace(" ", "-"), 60) if watched
                          else plain(command, out, dict(os.environ), 60))
        dumps = len(list(folder.glob("*.dmp"))) - before
        said = "none" if end is None else hex(end)
        if watched:
            fine = end == watched and dumps > 0 and any(n.endswith(" written") for n in notes)
            good &= fine
            print(f"{'ok  ' if fine else 'BAD '} {name}: ends with {said}, wanted {watched:#x}, {dumps} dumps", *notes, sep="\n       ")
        else:
            heap.append(end == 7)
            print(f"     {name}: ends with {said}, {'seen' if end == 7 else 'not seen'}")
        print((folder / "out.txt").read_text(errors="replace")[-600:], flush=True)
    works = heap == [True, False]
    print("dumps:", "work" if good else "DO NOT WORK", "| page heap:", "works" if works else "does not work")
    if place := os.environ.get("GITHUB_OUTPUT"):
        with open(place, "a", encoding="utf-8") as file:
            file.write(f"heap={'yes' if works else 'no'}\n")
    return 0 if good else 1


def run(a):
    folder = Path.cwd() / "crash-hunt" / a.name
    folder.mkdir(parents=True, exist_ok=True)
    python = page_heap() if a.page_heap else sys.executable
    ways, until = a.ways.split(","), time.monotonic() + a.minutes * 60
    lock, state = threading.Lock(), collections.Counter()
    ends = {way: collections.Counter() for way in ways}
    took = collections.defaultdict(list)
    shown = []

    def one(_):
        while True:
            with lock:
                if time.monotonic() > until or state["started"] >= a.processes or state["crashes"] >= a.stop or state["failed"] >= 5:
                    return
                n = state["started"]
                state["started"] += 1
            way, watched = ways[n % len(ways)], WINDOWS and (n // len(ways)) % 2 == 0
            place = folder / f"{n:05d}"
            place.mkdir()
            environment = dict(os.environ, HUNT_WAY=way, COVERAGE_FILE=str(place / ".coverage"),
                               PYTHONPATH=os.pathsep.join(["src", str(HERE), os.environ.get("PYTHONPATH", "")]))
            command = [python, "-u", "-m", "coverage", "run", "-m", "pytest", "-q", "-p", "hunt_way", "-p", "no:cacheprovider",
                       "-o", "faulthandler_timeout=300", "--basetemp", str(place / "t"), *(f"{TEST}[{case}]" for case in CASES)]
            began, patience = time.monotonic(), HANGS_S * (4 if a.page_heap else 1)
            with open(place / "out.txt", "w", encoding="utf-8", errors="replace") as out:
                end, notes = (debugged(command, out, environment, place / "dump", patience) if watched
                              else plain(command, out, environment, patience))
            seconds = time.monotonic() - began
            text = (place / "out.txt").read_text(encoding="utf-8", errors="replace")
            crash = end is None or end not in (0, 1, 2, 3, 4, 5)
            with lock:
                ends[way]["hangs" if end is None else "ok" if end == 0 else "crash " + hex(end) if crash else "test failed"] += 1
                took[way].append(seconds)
                state["crashes"] += crash
                state["failed"] += end != 0 and not crash
                if end != 0:
                    shown.append({"process": n, "way": way, "debugger": watched, "end": end and hex(end), "notes": notes})
                    print(f"--- process {n}, {way}, debugger {watched}, ends with {end and hex(end)}", *notes, text[-6000:], sep="\n", flush=True)
            if end == 0:
                shutil.rmtree(place, ignore_errors=True)
            else:
                shutil.rmtree(place / "t", ignore_errors=True)

    with ThreadPoolExecutor(a.at_once) as pool:
        list(pool.map(one, range(a.at_once)))
    result = {"name": a.name, "machine": platform.machine(), "python": platform.python_version(), "page_heap": a.page_heap, "ways": {}}
    print(f"\n== {a.name}: {platform.machine()}, Python {platform.python_version()}, page heap {a.page_heap}")
    for way in ways:
        total = sum(ends[way].values())
        crashes = sum(n for what, n in ends[way].items() if what.startswith("crash") or what == "hangs")
        low, high = limit(crashes, total, "lower"), limit(crashes, total, "upper")
        middle = sorted(took[way])[len(took[way]) // 2] if took[way] else 0
        result["ways"][way] = {"processes": total, "ends": dict(ends[way]), "crashes": crashes, "low": low, "high": high, "seconds": middle}
        print(f"{way:5} {total:5} processes, {crashes} crashes or hangs, 95 %: {low:.2%} to {high:.2%}, {middle:.1f} s each, {dict(ends[way])}")
    result["shown"] = shown
    (folder / "results.json").write_text(json.dumps(result, indent=1))
    # A failed test is no crash, but it means that the run measured something else.
    return 1 if state["failed"] >= 5 else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=("check", "pictures", "run"))
    parser.add_argument("name", nargs="?", default="run")
    parser.add_argument("processes", nargs="?", type=int, default=10)
    parser.add_argument("minutes", nargs="?", type=float, default=1)
    parser.add_argument("--ways", default="asis")
    parser.add_argument("--at-once", type=int, default=4)
    parser.add_argument("--stop", type=int, default=3)
    parser.add_argument("--page-heap", action="store_true")
    options = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")  # a test's output may hold what the runner's code page lacks
    if options.what == "pictures":
        raise SystemExit(subprocess.run([page_heap(), str(HERE / "pictures.py")], timeout=600).returncode)
    raise SystemExit(check() if options.what == "check" else run(options))
