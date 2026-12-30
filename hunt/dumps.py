"""What small memory dumps of crashed programs say: the error, the module and place, the callers of every thread.

    dumps.py <folder>     every *.dmp below it (at most 8)
Prints the names of modules and of the nearest function each one exports, never the content of memory, an address or a
path. Standard library only.
"""

import bisect
import functools
import ntpath
import struct
import sys
from pathlib import Path

FAST_FAIL = {2: "stack cookie overwritten", 3: "damaged list, usually the heap", 4: "wrong stack", 7: "abort()",
             10: "call to a wrong address (control flow guard)", 48: "heap or handle check"}


@functools.lru_cache(None)
def exports(file):
    """(place, name) of every function a library gives to others, in order. Empty when it can't be read."""
    try:
        data = Path(file).read_bytes()
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        sections, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        table = [struct.unpack_from("<IIII", data, pe + 24 + optional + 40 * n + 8) for n in range(sections)]

        def at(place):
            return next(place - start + raw for size, start, raw_size, raw in table if start <= place < start + max(size, raw_size))

        names, functions = [], at(struct.unpack_from("<I", data, pe + 24 + 112)[0])
        count, of_functions, of_names, of_numbers = struct.unpack_from("<IIII", data, functions + 24)
        for n in range(count):
            name = at(struct.unpack_from("<I", data, at(of_names) + 4 * n)[0])
            number = struct.unpack_from("<H", data, at(of_numbers) + 2 * n)[0]
            place = struct.unpack_from("<I", data, at(of_functions) + 4 * number)[0]
            names.append((place, data[name : data.index(0, name)].decode("ascii", "replace")))
        return sorted(names)
    except (OSError, struct.error, StopIteration, ValueError):
        return []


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
            modules.append((base, size, data[name + 4 : name + 4 + length].decode("utf-16-le")))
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
        for base, size, file in modules:
            if base <= address < base + size:
                known, place = exports(file), address - base
                n = bisect.bisect_right(known, (place, "\x7f")) - 1
                near = f"{known[n][1]}+0x{place - known[n][0]:x}" if n >= 0 else f"start+0x{place:x}"
                return f"{ntpath.basename(file)}!{near}"
        return "no module, near 0" if address < 0x10000 else "no module"

    def word(address):
        for start, size, where in memory:
            if start <= address <= start + size - 8:
                return struct.unpack_from("<Q", data, where + address - start)[0]
        return None

    def callers(size, where):
        if size == 912:  # ARM64: the chain of frame pointers
            fp, lr, sp, pc = struct.unpack_from("<33Q", data, where + 8)[29:33]
            print("     at", named(pc), " from", named(lr))
            for _ in range(60):
                back, caller = word(fp), word(fp + 8)
                if not back or not caller:
                    break
                print("       <-", named(caller))
                fp = back
            return
        sp, pc = struct.unpack_from("<Q", data, where + 0x98)[0], struct.unpack_from("<Q", data, where + 0xF8)[0]
        print("     at", named(pc))
        seen = 0
        for n in range(1500):  # x64 has no such chain: whatever looks like a place in a program
            if (value := word(sp + 8 * n)) is None or seen > 40:
                break
            if "!" in (name := named(value)):
                print(f"       {name}")
                seen += 1

    thread, _, code, flags, _, address, number, _ = struct.unpack_from("<IIIIQQII", data, streams[6])
    details = struct.unpack_from("<15Q", data, streams[6] + 40)[: min(number, 15)]
    size, where = struct.unpack_from("<II", data, streams[6] + 160)
    reason = FAST_FAIL.get(details[0], "?") if code == 0xC0000409 and details else ""
    if code == 0xC0000005 and len(details) > 1:
        reason = f"{ {0: 'reads', 1: 'writes', 8: 'runs'}.get(details[0], '?') } {'near 0' if details[1] < 0x10000 else 'elsewhere'}"
    print(f"--- {path.name}: error {code:#x} at {named(address)} {reason}; {len(threads)} threads")
    callers(size, where)
    for tid, context_size, context in threads:
        if tid != thread:
            print("   another thread")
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
