"""Temporary probe, never merged: why `test_a_check_ends_with_the_server_that_started_it` saw
processes of the check's tree alive 10 s after the server was killed (Windows, Python 3.11, once).

Each run repeats that test's steps and writes one `PROBE {json}` line: every PID the test's
process_tree() found, with name, parent and creation time from one process listing before the kill,
whether it is older than its listed parent (then the parent link is stale: Windows keeps a dead
parent's PID, and a new process may get it), when alive() first said it ended, and for those still
alive after 10 s whether the PID now belongs to a process with another creation time (reused PID).
It never fails; leftovers that are really ours are killed so the next run starts clean.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

import test_updater as T
from test_updater import NEW, SERVER_WITH_CHECKS, WAIT_S, alive, process_tree, until, world  # noqa: F401
from reel_lens import updater

RUNS = int(os.environ.get("PROBE_RUNS", "3"))


def listing() -> dict[int, dict]:
    """pid -> name, parent and creation time (an opaque, comparable number), from one listing."""
    info: dict[int, dict] = {}
    if os.name == "nt":
        script = (
            "Get-CimInstance Win32_Process | ForEach-Object "
            '{ "$($_.ProcessId)|$($_.ParentProcessId)|$($_.Name)|$($_.CreationDate.ToFileTimeUtc())" }'
        )
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True).stdout
        for line in out.splitlines():
            parts = line.strip().split("|")
            if len(parts) == 4 and parts[0].isdigit() and parts[1].isdigit():
                info[int(parts[0])] = {"ppid": int(parts[1]), "name": parts[2], "created": int(parts[3] or 0)}
    else:
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                stat = open(f"/proc/{entry}/stat").read()
            except OSError:
                continue
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            rest = stat[stat.rindex(")") + 2:].split()
            info[int(entry)] = {"ppid": int(rest[1]), "name": name, "created": int(rest[19])}
    return info


@pytest.mark.parametrize("run", range(RUNS))
def test_probe(world, run):
    world.install()
    world.index.publish(NEW)
    world.index.hold("/simple/yt-dlp/")
    pidfile = world.tmp / "check.pid"
    server = subprocess.Popen(
        [sys.executable, "-I", "-c", SERVER_WITH_CHECKS, str(world.ext), str(pidfile)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "UV_HTTP_TIMEOUT": str(10 * WAIT_S)},
    )
    log = world.state / "update.log"
    record: dict = {"run": run, "python": sys.version.split()[0], "server": server.pid}
    try:
        until(lambda: world.index.held("/simple/yt-dlp/") and pidfile.exists(), "uv to ask the index")
        check = int(pidfile.read_text())
        until(lambda: len(process_tree(check)) > 1, "uv to run under the check")
        tree = process_tree(check)
        before = listing()
        record["check"] = check
        entries = []
        for pid in tree:
            me = before.get(pid, {})
            parent = before.get(me.get("ppid", -1), {})
            entries.append({
                "pid": pid, "name": me.get("name"), "ppid": me.get("ppid"), "created": me.get("created"),
                "parent_name": parent.get("name"),
                "older_than_parent": bool(me and parent and me["created"] < parent["created"]),
                "alive_before": alive(pid),
            })
        server.kill()
        server.communicate(timeout=WAIT_S)
        start = time.monotonic()
        ended: dict[int, float] = {}
        while time.monotonic() - start < 30 and len(ended) < len(tree):
            for pid in tree:
                if pid not in ended and not alive(pid):
                    ended[pid] = round(time.monotonic() - start, 3)
            time.sleep(0.1)
        after = listing()
        for entry in entries:
            pid = entry["pid"]
            entry["ended_after_s"] = ended.get(pid)
            now = after.get(pid)
            entry["now"] = None if now is None else {"name": now["name"], "created": now["created"], "ppid": now["ppid"]}
            entry["reused"] = bool(now and entry["created"] is not None and now["created"] != entry["created"])
        record["tree"] = entries
        record["old_test_fails"] = any(e["ended_after_s"] is None or e["ended_after_s"] > 10 for e in entries)
        record["real_leftovers"] = [
            e["pid"] for e in entries
            if (e["ended_after_s"] is None or e["ended_after_s"] > 10) and not e["older_than_parent"] and not e["reused"]
        ]
        for pid in record["real_leftovers"]:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        record["log"] = log.read_text(encoding="utf-8")[-400:] if log.exists() else None
    except BaseException as exc:  # record and go on with the next run
        record["error"] = f"{type(exc).__name__}: {exc}"[:500]
    finally:
        if server.poll() is None:
            server.kill()
        world.index.release()
        sys.__stderr__.write("PROBE " + json.dumps(record) + "\n")
        sys.__stderr__.flush()
