"""Look for a crash that showed once when Python ended after tests/test_sheets.py (Windows x64, oldest versions).

    crash_hunt.py check                                      does a crash leave a dump here?
    crash_hunt.py run <name> <processes> <minutes> --what sheets|server|whisper|busy|idle [--video f] [--at-once 4] [--stop 3]

sheets: one process runs the whole of tests/test_sheets.py, as the CI job does. server: one process is the server as an
app starts it; it looks at a video, gives single frames, then its pipe is closed. whisper: the same with Whisper loaded, busy: Whisper is
still listening when the pipe is closed. idle: idle_end.py, whose thread wakes 0 to 0.4 s after its work.
The name of a run must not hold the word sheet: a test looks for it in a text that names the file.
Every second process runs under a small debugger (this script), which writes a minidump at the first bad access and at a
fast fail; the others run without, because a debugger changes the timing, and with Python's faulthandler, whose trace
shows a crash inside Python's end. Results: one line per crash, a table, results.json. Standard library only. The dumps
stay in the folder of the run; read them with dumps.py.
"""

import argparse
import collections
import ctypes
import json
import math
import os
import platform
import re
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
HANGS_S = 600
CRASHES = {0xC0000005: "bad access", 0xC0000409: "fast fail", 0xC0000374: "heap damaged", 0xC00000FD: "stack full",
           0xC000001D: "bad instruction", 0x80000002: "misaligned"}
DUMPING = threading.Lock()  # Windows' dbghelp works for one thread at a time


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


def public(text):
    """The lines of a program's output that may stand in a public log: what crashed and in which function, no paths."""
    kept = []
    for line in text.splitlines():
        if found := re.match(r'\s*File "(.*)", line (\d+) in (\S+)', line):
            file = found[1].replace("\\", "/").rsplit("/", 1)[-1]
            kept.append(f"  {file}:{found[2]} {found[3]}")
        elif found := re.match(r"(FAILED|ERROR) tests/(test_\w+\.py::\w+)", line):
            kept.append(" ".join(found.groups()))
        elif found := re.match(r"(Windows fatal exception: [\w ]+|Fatal Python error: \w+|(?:Current t|T)hread|terminate called[\w ]*"
                               r"|END BEGINS.*|Whisper \w+|[\d]+ (?:passed|failed)[\w ,]*)", line):
            kept.append(found[1])
    return "\n".join(kept[-120:])


def begin(command, out, environment, talk, **more):
    if not talk:
        return subprocess.Popen(command, stdout=out, stderr=out, stdin=subprocess.DEVNULL, env=environment, **more)
    program = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=out, env=environment, **more)
    threading.Thread(target=talk, args=(program,), daemon=True).start()
    return program


def debugged(command, out, environment, dump, seconds, talk=None):
    """Run a program under this thread as its debugger. Returns (exit code or None if it hung, what happened)."""
    k, notes = _kernel(), []
    environment = dict(environment, _NO_DEBUG_HEAP="1")  # else the heap of a debugged program is another one
    program = begin(command, out, environment, talk, creationflags=2)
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
                name = Path(f"{dump}-{dumps}.dmp")
                did = write_dump(k, event.pid, event.tid, info.record, name) if dumps < 4 else "enough dumps"
                dumps += 1
                notes.append(f"{'first' if info.first else 'second'} chance {code:#x} ({CRASHES[code]}); {name.name} {did}")
        elif event.kind in (3, 6) and event.u.words[0]:
            k.CloseHandle(event.u.words[0])  # the file of a program or library
        ended = event.kind == 5
        code = event.u.code
        k.ContinueDebugEvent(event.pid, event.tid, answer)
        if ended:
            program.wait()
            return (None if "hangs" in notes else code), notes


def plain(command, out, environment, seconds, talk=None):
    program = begin(command, out, environment, talk)
    try:
        return program.wait(seconds) & 0xFFFFFFFF, []
    except subprocess.TimeoutExpired:
        program.kill()
        program.wait()
        return None, ["hangs"]


def session(video, said):
    """What an app does: a look at the video, single frames, then it closes the pipe. Puts the outcome into `said`."""
    def talk(program):
        def send(**message):
            program.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
            program.stdin.flush()

        def answer(number):
            for line in program.stdout:
                if (message := json.loads(line)).get("id") == number:
                    return message
            raise EOFError(f"no answer to {number}")

        try:
            client = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "hunt", "version": "1"}}
            send(id=1, method="initialize", params=client)
            answer(1)
            send(method="notifications/initialized")
            for number, name, given in ((2, "watch_file", {"path": video, "transcribe": False}), (3, "frames_at", {"path": video, "seconds": [1]})):
                send(id=number, method="tools/call", params={"name": name, "arguments": given})
                result = answer(number).get("result") or {}
                fine = not result.get("isError") and any(c["type"] == "image" for c in result.get("content", ()))
                said.append(f"{name} {'fine' if fine else 'WRONG'}")
            said.append(time.monotonic())
            program.stdin.close()
        except Exception as exc:
            said.append(f"WRONG {type(exc).__name__}")
            program.kill()
    return talk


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
    """When a crash would leave no dump, the runs go without the debugger and only count."""
    folder = Path.cwd() / "crash-hunt" / "check"
    folder.mkdir(parents=True, exist_ok=True)
    # A thread that starts at address 16: a real crash. ctypes.string_at(0) is none, ctypes turns it into an OSError.
    wild = ("import ctypes, time; k = ctypes.windll.kernel32; "
            "k.CreateThread(None, ctypes.c_size_t(0), ctypes.c_void_p(16), None, 0, None); time.sleep(20)")
    # The same from C's list of things to do at the end, after Python is gone.
    late = ("import ctypes; c = ctypes.CDLL('ucrtbase'); c._crt_atexit.argtypes = [ctypes.c_void_p]; "
            "print('registered', c._crt_atexit(ctypes.c_void_p(16)), flush=True)")
    good = True
    for name, code, watched in (("a wild thread", wild, 0xC0000005), ("a crash after the end of Python", late, 0xC0000005),
                                ("abort", "import os; os.abort()", 0xC0000409)):
        with open(folder / "out.txt", "w") as out:
            before = len(list(folder.glob("*.dmp")))
            end, notes = debugged([sys.executable, "-c", code], out, dict(os.environ), folder / name.replace(" ", "-"), 60)
        dumps = len(list(folder.glob("*.dmp"))) - before
        fine = end == watched and dumps > 0 and any(n.endswith(" written") for n in notes)
        good &= fine or code == late
        print(f"{'ok  ' if fine else 'BAD '} {name}: ends with {'none' if end is None else hex(end)}, wanted {watched:#x}, {dumps} dumps", *notes, sep="\n       ")
    print("dumps:", "work" if good else "DO NOT WORK, the runs go without the debugger")
    if not good:
        (folder / "no-dumps").touch()
    return 0


def run(a):
    folder = Path.cwd() / "crash-hunt" / a.name
    folder.mkdir(parents=True, exist_ok=True)
    video = str(Path(a.video).resolve()) if a.video else None
    until, lock, state = time.monotonic() + a.minutes * 60, threading.Lock(), collections.Counter()
    ends = {"debugger": collections.Counter(), "alone": collections.Counter()}
    took, closing, shown, marks = [], [], [], collections.Counter()

    def one(_):
        while True:
            with lock:
                if time.monotonic() > until or state["started"] >= a.processes or state["crashes"] >= a.stop or state["failed"] >= 5:
                    return
                n = state["started"]
                state["started"] += 1
            watched = WINDOWS and n % 2 == 0 and not (folder.parent / "check" / "no-dumps").exists()
            place = folder / f"{n:05d}"
            place.mkdir()
            environment = dict(os.environ, PYTHONPATH=os.pathsep.join(["src", str(HERE), os.environ.get("PYTHONPATH", "")]))
            if not watched:
                environment["PYTHONFAULTHANDLER"] = "1"  # pytest gives it back when the tests are over
            said, talk = [], None
            if a.what == "sheets":
                command = [sys.executable, "-u", "-m", "pytest", "-q", "-p", "hunt_end", "-p", "no:cacheprovider",
                           "-o", "faulthandler_timeout=300", "--basetemp", str(place / "t"), "tests/test_sheets.py"]
            elif a.what == "idle":
                command = [sys.executable, str(HERE / "idle_end.py"), video, str(n % 80 / 200)]
            else:
                command = [sys.executable, "-m", "reel_lens.server"] if a.what == "server" else [sys.executable, str(HERE / "server_with_whisper.py"), *["busy"][: a.what == "busy"]]
                talk = session(video, said)
            began = time.monotonic()
            with open(place / "out.txt", "w", encoding="utf-8", errors="replace") as out:
                end, notes = (debugged(command, out, environment, place / "dump", HANGS_S, talk) if watched
                              else plain(command, out, environment, HANGS_S, talk))
            now = time.monotonic()
            text = (place / "out.txt").read_text(encoding="utf-8", errors="replace")
            crash = end is None or end not in (0, 1, 2, 3, 4, 5)
            wrong = any(isinstance(x, str) and "WRONG" in x for x in said)
            with lock:
                ends["debugger" if watched else "alone"]["hangs" if end is None else "crash " + hex(end) if crash else "ok" if end == 0 and not wrong else "failed"] += 1
                took.append(now - began)
                closing.extend(now - x for x in said if isinstance(x, float))
                marks.update(line for line in text.splitlines() if line.startswith(("END BEGINS", "Whisper listened", "Whisper begins")))
                state["crashes"] += crash
                state["failed"] += (end != 0 or wrong) and not crash
                if end != 0 or wrong:
                    shown.append({"process": n, "debugger": watched, "end": end and hex(end), "notes": notes})
                    print(f"--- process {n}, debugger {watched}, ends with {end and hex(end)}", *notes, *(x for x in said if isinstance(x, str)), public(text), sep="\n", flush=True)
            if end == 0:
                shutil.rmtree(place, ignore_errors=True)
            else:
                shutil.rmtree(place / "t", ignore_errors=True)

    with ThreadPoolExecutor(a.at_once) as pool:
        list(pool.map(one, range(a.at_once)))
    total = sum(sum(c.values()) for c in ends.values())
    crashes = sum(n for c in ends.values() for what, n in c.items() if what.startswith("crash") or what == "hangs")
    low, high = limit(crashes, total, "lower"), limit(crashes, total, "upper")
    middle = sorted(took)[len(took) // 2] if took else 0
    result = {"name": a.name, "what": a.what, "machine": platform.machine(), "python": platform.python_version(), "processes": total,
              "crashes": crashes, "low": low, "high": high, "seconds": middle, "ends": {k: dict(v) for k, v in ends.items()}, "shown": shown}
    print(f"\n== {a.name}: {platform.machine()}, Python {platform.python_version()}: {total} processes, {crashes} crashes or hangs, "
          f"95 %: {low:.2%} to {high:.2%}, {middle:.1f} s each, {result['ends']}")
    if closing:
        print(f"   from the closed pipe to the end of the server: middle {sorted(closing)[len(closing) // 2]:.2f} s, longest {max(closing):.2f} s")
    for line, n in marks.most_common(5):
        print(f"   {n} times: {line}")
    (folder / "results.json").write_text(json.dumps(result, indent=1))
    # A failed test is no crash, but it means that the run measured something else.
    return 1 if state["failed"] >= 5 else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("do", choices=("check", "run"))
    parser.add_argument("name", nargs="?", default="run")
    parser.add_argument("processes", nargs="?", type=int, default=10)
    parser.add_argument("minutes", nargs="?", type=float, default=1)
    parser.add_argument("--what", choices=("sheets", "server", "whisper", "busy", "idle"), default="sheets")
    parser.add_argument("--video")
    parser.add_argument("--at-once", type=int, default=4)
    parser.add_argument("--stop", type=int, default=3)
    options = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")  # a test's output may hold what the runner's code page lacks
    raise SystemExit(check() if options.do == "check" else run(options))
