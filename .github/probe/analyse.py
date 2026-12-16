"""Throwaway: where each download() call of a probe run spent its time. Usage: analyse.py probe.jsonl [slow_s]"""

import json
import sys

path = sys.argv[1]
slow = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
records = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def spans(events):
    """Seconds between each '<name>' and its '<name' partner, and a few named stretches."""
    out, open_at, first = {}, {}, {}
    for name, at in events:
        first.setdefault(name, at)
        if name.endswith(">"):
            open_at[name[:-1]] = at
        elif name.startswith("<"):
            key = name[1:].split(" ")[0]
            for candidate in list(open_at):
                if candidate == key or candidate.startswith(key):
                    out[candidate] = max(out.get(candidate, 0.0), at - open_at.pop(candidate))
                    break
    end = events[-1][1]
    stop = next((at for name, at in events if name.startswith("stop ")), None)
    if "budget.start" in first:
        out["before the download"] = first["budget.start"]
        if stop is not None:
            out["download until stop"] = stop - first["budget.start"]
    if stop is not None:
        out["after the stop"] = end - stop
    return out


worst = {}
for record in records:
    record["spans"] = spans(record["events"])
    for key, value in record["spans"].items():
        worst.setdefault(key, []).append(value)

print(f"{len(records)} calls")
for key, values in sorted(worst.items()):
    values.sort()
    print(f"{key:32} n={len(values):4}  median {values[len(values) // 2]:7.3f}  p99 {values[int(len(values) * 0.99)]:7.3f}  max {values[-1]:7.3f}")

print()
quiet = ("download until stop", "ydl.process_ie_result", "lock", "ydl.urlopen", "retry_pause")
for record in records:
    odd = {k: round(v, 3) for k, v in record["spans"].items() if v > slow and not k.startswith(quiet)}
    if odd:
        print(record["test"].split("::")[-1], "at", record["at"], "wall", record.get("wall"), "total", record["total"], odd)
        print("   ", record["most"], record["counts"])
        print("   ", " | ".join(f"{name} {at}" for name, at in record["events"]))

sample = next((r for r in records if "trickle_under_one_block" in r["test"]), None)
if sample:
    print("\na usual call:", sample["test"].split("::")[-1], "total", sample["total"], sample["most"], sample["counts"])
    print("   ", " | ".join(f"{name} {at}" for name, at in sample["events"]))
late = [r for r in records if "deadline" in r["test"] and r["total"] > 2.6 and "another_call" not in r["test"]]
print(f"\n{len(late)} calls of the deadline tests took over 2.6 s")
for record in late:
    print(record["test"].split("::")[-1], "at", record["at"], "total", record["total"], record["most"], record["counts"])
    print("   ", " | ".join(f"{name} {at}" for name, at in record["events"]))

stacks = path + ".stacks.txt"
try:
    text = open(stacks, encoding="utf-8", errors="replace").read()
except OSError:
    text = ""
shown = 0
for section in text.split("\n=== ")[1:]:
    if "Timeout (" not in section or shown >= 25:
        continue
    shown += 1
    lines = section.splitlines()
    print("\n=== " + "\n".join(lines[:150]) + ("\n... (cut)" if len(lines) > 150 else ""))
