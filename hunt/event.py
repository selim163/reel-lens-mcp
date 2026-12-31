"""Does Windows itself say in which module a program crashed? And where does tests/test_sheets.py crash when Python ends?

    event.py check             three crashes on purpose, each with the error mode of this job and with Windows' own
    event.py sheets <minutes>  tests/test_sheets.py as the job `lowest` runs it, four at a time, until the time is over

Windows writes event 1000 into its log when a program crashes, unless the program has inherited the error mode that turns this off
(SEM_NOGPFAULTERRORBOX). Nobody watches the program itself. Printed are the names of the program and the module, the code and the
offset in the module: no path, no memory. Error reports to Microsoft are off (`Disabled`), and no dump is made. Standard library only.
"""

import collections
import ctypes
import os
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

OWN_MODE = 0x04000000  # CREATE_DEFAULT_ERROR_MODE
FIELDS = ("AppName", "AppVersion", "AppTimeStamp", "ModuleName", "ModuleVersion", "ModuleTimeStamp", "ExceptionCode", "FaultingOffset", "ProcessId")
SHOWN = ("AppName", "ModuleName", "ModuleVersion", "ExceptionCode", "FaultingOffset")
ASK = "*[System[Provider[@Name='Application Error'] and (EventID=1000)]]"


def events(text):
    """The fields of each event, by name, and by place where an older Windows gives no names."""
    root = ET.fromstring(f"<all>{text}</all>")
    for event in root.iter("{http://schemas.microsoft.com/win/2004/08/events/event}EventData"):
        data = list(event)
        yield {d.get("Name") or FIELDS[n]: (d.text or "") for n, d in enumerate(data) if d.get("Name") or n < len(FIELDS)}


def said(pid, seconds=15):
    """What Windows wrote about this process, and after how long."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        done = subprocess.run(["wevtutil", "qe", "Application", f"/q:{ASK}", "/rd:true", "/c:20", "/f:xml"], capture_output=True, timeout=30)
        for found in events(done.stdout.decode("utf-8", "replace")):
            if int(found.get("ProcessId") or "0", 16) == pid:
                return " ".join(Path(found.get(f, "")).name for f in SHOWN), time.monotonic() - began
        time.sleep(0.5)
    return "no event", seconds


def reports_off():
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Windows Error Reporting") as key:
        for name in ("Disabled", "DontShowUI", "DontSendAdditionalData"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def check():
    print("error mode of this job:", hex(ctypes.windll.kernel32.GetErrorMode()), flush=True)
    running = "import faulthandler; faulthandler._read_null()"
    late = ("import ctypes; c = ctypes.CDLL('ucrtbase'); c._crt_atexit.argtypes = [ctypes.c_void_p]; c._crt_atexit(ctypes.c_void_p(16))")
    for name, code in (("while Python runs", running), ("after the end of Python", late), ("abort", "import os; os.abort()")):
        for mode, flags in (("inherited", 0), ("Windows' own", OWN_MODE)):
            began = time.monotonic()
            program = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
            try:
                end = hex(program.wait(45) & 0xFFFFFFFF)
            except subprocess.TimeoutExpired:
                program.kill()
                end = "HANGS"
            took = time.monotonic() - began
            what, after = said(program.pid, 15 if flags else 5)
            print(f"{name}, error mode {mode}: {end} after {took:.1f} s; {what} ({after:.1f} s later)", flush=True)


def sheets(minutes):
    sys.path.insert(0, "scripts")
    import ci_tests

    until, ends, lock, number = time.monotonic() + minutes * 60, collections.Counter(), threading.Lock(), iter(range(1000))
    work = Path(os.environ["RUNNER_TEMP"]) / "whole"
    work.mkdir()

    def one():
        while time.monotonic() < until:
            with lock:
                n = next(number)
            began = time.monotonic()
            with open(work / f"{n}.txt", "wb") as out:
                program = subprocess.Popen(ci_tests.command("tests/test_sheets.py", work / str(n)), stdin=subprocess.DEVNULL, stdout=out, stderr=out, creationflags=OWN_MODE)
                try:
                    end = program.wait(max(1, until - time.monotonic()))
                except subprocess.TimeoutExpired:
                    program.kill()
                    ends["out of time"] += 1
                    return
            took = time.monotonic() - began
            count = ci_tests.summary(ci_tests.counts((work / f"{n}.txt").read_text(errors="replace")))
            ends[hex(end)] += 1
            print(f"run {n}: ends with {end:#x} after {took:.0f} s, {count}", said(program.pid)[0] if end > 0xFF else "", flush=True)

    threads = [threading.Thread(target=one) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print("ends:", dict(ends))


if __name__ == "__main__":
    reports_off()
    check() if sys.argv[1] == "check" else sheets(float(sys.argv[2]))
