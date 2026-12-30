"""What small memory dumps of crashed programs say: the error, the module and place, the callers of every thread.

    dumps.py <folder>     every *.dmp below it (at most 8)
Prints names of modules, offsets and numbers, never the content of memory. Standard library only.
"""

import struct
import sys
from pathlib import Path

FAST_FAIL = {2: "stack cookie overwritten", 3: "damaged list, usually the heap", 4: "wrong stack", 7: "abort()",
             10: "call to a wrong address (control flow guard)", 48: "heap or handle check"}


def look(path):
    data = path.read_bytes()
    assert data[:4] == b"MDMP", "no minidump"
    count, directory = struct.unpack_from("<II", data, 8)
    streams = {}
    for n in range(count):
        kind, size, place = struct.unpack_from("<III", data, directory + 12 * n)
        streams[kind] = place
    modules, memory, threads = [], [], []
    if 4 in streams:
        for n in range(struct.unpack_from("<I", data, streams[4])[0]):
            base, size, _, _, name = struct.unpack_from("<QIIII", data, streams[4] + 4 + 108 * n)
            length = struct.unpack_from("<I", data, name)[0]
            modules.append((base, size, data[name + 4 : name + 4 + length].decode("utf-16-le").rsplit("\\", 1)[-1]))
    if 5 in streams:
        for n in range(struct.unpack_from("<I", data, streams[5])[0]):
            memory.append(struct.unpack_from("<QII", data, streams[5] + 4 + 16 * n))
    if 9 in streams:
        number, where = struct.unpack_from("<QQ", data, streams[9])
        for n in range(number):
            start, size = struct.unpack_from("<QQ", data, streams[9] + 16 + 16 * n)
            memory.append((start, size, where))
            where += size
    if 3 in streams:
        for n in range(struct.unpack_from("<I", data, streams[3])[0]):
            tid, _, _, _, _, start, size, where, context_size, context = struct.unpack_from("<IIIIQQIIII", data, streams[3] + 4 + 48 * n)
            memory.append((start, size, where))
            threads.append((tid, context_size, context))

    def named(address):
        address &= 0x7FFFFFFFFFFF
        return next((f"{m}+0x{address - base:x}" for base, size, m in modules if base <= address < base + size), hex(address))

    def word(address):
        for start, size, where in memory:
            if start <= address <= start + size - 8:
                return struct.unpack_from("<Q", data, where + address - start)[0]
        return None

    def callers(size, where):
        if size == 912:  # ARM64: the chain of frame pointers
            fp, lr, sp, pc = struct.unpack_from("<33Q", data, where + 8)[29:33]
            print("     pc", named(pc), " lr", named(lr), f" sp {sp:#x}")
            for _ in range(60):
                back, caller = word(fp), word(fp + 8)
                if not back or not caller:
                    break
                print("       <-", named(caller))
                fp = back
            return
        sp, pc = struct.unpack_from("<Q", data, where + 0x98)[0], struct.unpack_from("<Q", data, where + 0xF8)[0]
        print("     pc", named(pc), f" sp {sp:#x}")
        seen = 0
        for n in range(1500):  # x64 has no such chain: whatever looks like a place in a program
            if (value := word(sp + 8 * n)) is None or seen > 40:
                break
            if "+0x" in (name := named(value)):
                print(f"       sp+{8 * n:x} {name}")
                seen += 1

    thread, _, code, flags, _, address, number, _ = struct.unpack_from("<IIIIQQII", data, streams[6])
    details = struct.unpack_from("<15Q", data, streams[6] + 40)[: min(number, 15)]
    size, where = struct.unpack_from("<II", data, streams[6] + 160)
    reason = FAST_FAIL.get(details[0], "?") if code == 0xC0000409 and details else ""
    if code == 0xC0000005 and len(details) > 1:
        reason = f"{ {0: 'reads', 1: 'writes', 8: 'runs'}.get(details[0], '?') } {details[1]:#x}"
    print(f"--- {path.name}: thread {thread:#x}, error {code:#x} at {named(address)} {reason}, details {[hex(d) for d in details]}")
    callers(size, where)
    for tid, context_size, context in threads:
        if tid != thread:
            print(f"   thread {tid:#x}")
            callers(context_size, context)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    found = sorted(Path(sys.argv[1]).rglob("*.dmp"))
    for one in found[:8]:
        try:
            look(one)
        except (struct.error, KeyError, UnicodeDecodeError, AssertionError) as exc:
            print(one.name, one.stat().st_size, "not readable:", repr(exc))
    print(len(found), "dumps")
