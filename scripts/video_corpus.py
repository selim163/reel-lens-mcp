"""How many links of a fixed list reel-lens can watch, per site, and what stopped it on the others.

    python scripts/video_corpus.py pick links.tsv [--also more.tsv]
    python scripts/video_corpus.py run links.tsv results.jsonl [--with "uvx --python=3.13 --from reel-lens-mcp==0.5.1 python"]
    python scripts/video_corpus.py report links.tsv results.jsonl [--against older.jsonl]

Needs the internet and is not part of CI: sites change, block data centres and take videos down, so a
result says something about one day and one network. Keep the list and the results outside the repository
(it holds no links to other people's videos).

- `pick` takes the links from yt-dlp's extractor tests, by the rules in `picked` and the numbers in
  SITES, so nobody chooses them by how well they work. --also adds lines of your own, such as a link from a
  bug report. The list stays as it is from then on: a link that fails is a result, not a mistake in the list.
- `run` calls watch_video for one link after the other, each in its own process with a time limit, so a
  crash or a hang costs one link. --with names the Python to use, to compare versions of reel-lens on the
  same list. It writes a line per link and goes on where it stopped when it is started again. Models and
  videos go into a folder of its own next to the results; each video is deleted after its link. The server gets
  the whole time limit to answer (REEL_LENS_REPLY_SECONDS), because nobody asks for the rest of a transcript
  here. So the rates say whether a link works, not how much the first answer holds with the default setting.
- `report` counts every link of the list, those not tried too. The second rate leaves out links whose
  error says that the site does not show the video to everyone (NOT_PUBLIC); they are listed all the same.
  A removed video and a site that moved its addresses can give the same error, so look at those links in a
  browser before you quote the second rate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shlex
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import suppress
from pathlib import Path

# yt-dlp extractor -> how many of its test links, at most. More for the sites people ask about most.
SITES = {
    "youtube": 30, "TikTok": 6, "Instagram": 3, "twitter": 12, "vimeo": 10, "dailymotion": 2, "Reddit": 7,
    "facebook": 6, "twitch:clips": 2, "BiliBili": 5, "Rumble": 3, "Streamable": 2, "archive.org": 4, "Imgur": 3,
    "PeerTube": 4, "media.ccc.de": 2, "TedTalk": 1, "Pinterest": 3, "LinkedIn": 2, "Bluesky": 5,
    "SnapchatSpotlight": 2, "9gag": 2, "Tumblr": 4, "wikimedia.org": 2, "Douyin": 2, "Weibo": 2, "Wistia": 1,
    "Dropbox": 1, "SRGSSRPlay": 2, "ARDMediathek": 2,
}  # fmt: skip
LONGEST_S = 15 * 60  # reel-lens refuses videos over 20 minutes by default, and short ones are kinder to the sites
LIMIT_S = 15 * 60  # for one link, download and transcript included
GRACE_S = 60  # then the child is killed from outside; it normally ends itself at the limit
NOT_PUBLIC = {
    "AGE_RESTRICTED", "AUTHENTICATION_REQUIRED", "DRM_PROTECTED", "GEO_RESTRICTED", "LIVE_STREAM", "PRIVATE_VIDEO",
    "VIDEO_UNAVAILABLE",
}  # fmt: skip
REFUSED_HERE = {"BOT_CHECK", "HTTP_429"}  # the site turns this network away, whatever the video
# What reel-lens and yt-dlp log when they get past a failure by themselves.
RECOVERED = re.compile(r"; trying |; keeping the picture |Retrying (?:fragment \S+ )?\(\d+/\d+\)")
OUTCOMES = ("complete", "partial", "failed", "crashed", "timeout", "not tried")


def picked(tests: list[dict], most: int) -> list[tuple[str, float | None]]:
    """(link, length in seconds) of the first tests that name a single finished video anyone may see."""
    chosen: dict[str, float | None] = {}
    for test in tests:
        info = test.get("info_dict") or {}
        several = any(key in test for key in ("playlist", "playlist_mincount", "playlist_count", "playlist_maxcount"))
        length = info.get("duration")
        length = float(length) if isinstance(length, (int, float)) else None
        if (
            test.get("skip")
            or test.get("only_matching")
            or several
            or not str(test.get("url", "")).startswith("http")
            or info.get("age_limit")
            or info.get("live_status") in ("is_live", "is_upcoming")
            or (length is not None and not 0 < length <= LONGEST_S)
        ):
            continue
        chosen.setdefault(test["url"], length)
        if len(chosen) == most:
            break
    return list(chosen.items())


def pick(out: Path, also: Path | None) -> int:
    import yt_dlp.version
    from yt_dlp.extractor import gen_extractor_classes

    if out.exists():
        raise SystemExit(f"{out} exists. A list stays as it is; choose another name for a new one.")
    extractors = {ie.IE_NAME: ie for ie in gen_extractor_classes()}
    lines, seen = [], set()
    if also:
        for site, link, length in read_list(also):
            lines.append((site, link, length))
            seen.add(link)
    for site, most in SITES.items():
        tests = list(extractors[site].get_testcases()) if site in extractors else []
        lines += [(site, link, length) for link, length in picked(tests, most) if link not in seen]
    head = f"# site, link, length in seconds. Test links of yt-dlp {yt_dlp.version.__version__}.\n"
    out.write_text(
        head + "".join(f"{site}\t{link}\t{'' if length is None else f'{length:g}'}\n" for site, link, length in lines),
        encoding="utf-8",
    )
    print(f"{len(lines)} links from {len({site for site, *_ in lines})} sites in {out}, SHA-256 {digest(out)}")
    return 0


def read_list(path: Path) -> list[tuple[str, str, float | None]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            site, link, *rest = line.split("\t")
            rows.append((site, link, float(rest[0]) if rest and rest[0] else None))
    return rows


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_results(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    results = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {result["link"]: result for result in results}


def seconds(shown: str) -> float:
    """1:02:03.5 as seconds."""
    total = 0.0
    for part in shown.split(":"):
        total = total * 60 + float(part)
    return total


def outcome(blocks: list) -> dict:
    """What a watch_video answer holds, without the site's and the speaker's words (they stand between two equal lines)."""
    text = "\n".join(block for block in blocks if isinstance(block, str))
    ours = re.sub(r"^(===== video content \w+ =====)$.*?^\1$", "", text, flags=re.M | re.S)
    length = re.search(r"^Duration: ([\d:.]+)", ours, re.M)
    lacking = re.search(
        r"^(?:Partial result: |Transcript: failed |The transcript is NOT complete|There is NO transcript yet"
        r"|No still frames\. The file has a video track, but no frames ).*",
        ours,
        re.M,
    )
    images = sum(not isinstance(block, str) for block in blocks)
    return {
        "outcome": "partial" if lacking else "complete",
        "images": images,
        "length": seconds(length.group(1)) if length else None,
        "note": lacking.group()[:500] if lacking else "",
    }


def peak_memory() -> int | None:
    """The most memory in MB this process or one of its programs (ffmpeg, Node.js) had, or None."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        sizes = (ctypes.c_size_t * 10)()  # PROCESS_MEMORY_COUNTERS: two DWORDs, then sizes, the peak first
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        if not kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), sizes, ctypes.sizeof(sizes)):
            return None
        return sizes[1] // 2**20
    import resource

    unit = 2**20 if sys.platform == "darwin" else 2**10
    return max(resource.getrusage(who).ru_maxrss for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)) // unit


def show_attempts() -> None:
    """reel-lens drops yt-dlp's progress messages, and a repeated download attempt is one of them."""
    from reel_lens import download

    drop = download._StderrLogger.debug

    def debug(self, message: str) -> None:
        if "Retrying" in message:
            print(message, file=sys.stderr)
        drop(self, message)

    download._StderrLogger.debug = debug


def one(link: str, answer: Path, limit: float) -> None:
    """The child process: watch one link and write what came of it. Also run by older versions of reel-lens."""
    threading.Timer(limit, os._exit, (124,)).start()  # the parent may only reach a launcher such as uvx
    from reel_lens import __version__
    from reel_lens.server import watch_video

    show_attempts()
    with suppress(ImportError):  # versions before that one ran yt-dlp right here
        from reel_lens import loader

        loader.NAME = Path(__file__).stem  # yt-dlp's process starts with this file, see the end of it
        folders = [str(Path(__file__).resolve().parent), os.environ.get("PYTHONPATH")]
        os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, folders))
    result: dict = {"version": __version__}
    try:
        result |= outcome(watch_video(link))
    except Exception as exc:
        result |= {"outcome": "failed", "note": str(exc)[:1500] or repr(exc)}
    result["memory"] = peak_memory()
    answer.write_text(json.dumps(result), encoding="utf-8")
    os._exit(0)


def watch(command: list[str], link: str, limit: float, cache: Path) -> dict:
    # On Windows a process that is just ending can still have the log open. Then the log stays, and the run goes on.
    with tempfile.TemporaryDirectory(prefix="reel-lens-corpus-", ignore_cleanup_errors=True) as folder:
        answer, log = Path(folder) / "answer.json", Path(folder) / "log.txt"
        reply = min(math.ceil(limit), 3600)
        call = [*command, str(Path(__file__).resolve()), "one", link, str(answer), str(limit)]
        started = time.monotonic()
        with log.open("wb") as stream:  # a file, not a pipe: a process left behind would keep a pipe open
            child = subprocess.Popen(
                call,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=stream,
                env=os.environ | {"REEL_LENS_CACHE": str(cache), "REEL_LENS_REPLY_SECONDS": str(reply)},
            )
            try:
                code = child.wait(limit + GRACE_S)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                code = 124
        took = round(time.monotonic() - started, 1)
        said = log.read_text(encoding="utf-8", errors="replace")
        if answer.exists():
            result = json.loads(answer.read_text(encoding="utf-8"))
        else:
            result = {"outcome": "timeout" if code == 124 else "crashed", "note": f"exit code {code}\n{said[-1500:]}"}
        result["recovered"] = len(RECOVERED.findall(said))
    for video in (cache / "videos").glob("*"):
        if video.is_file() and not video.name.endswith(".lock"):
            video.unlink(missing_ok=True)
    return result | {"link": link, "took": took, "reply_seconds": reply}


def run(links: Path, results: Path, command: list[str], limit: float, pause: float) -> int:
    rows, done = read_list(links), read_results(results)
    cache = results.with_name(f"{results.stem}-cache").resolve()
    for number, (site, link, _) in enumerate(rows, 1):
        if link in done:
            continue
        result = watch(command, link, limit, cache) | {"site": site, "list": digest(links)}
        with results.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(result) + "\n")
        print(f"{number}/{len(rows)} {site}: {result['outcome']} after {result['took']} s", flush=True)
        time.sleep(pause)
    return 0


def kind(result: dict) -> str:
    from reel_lens.download import classify_download_error

    return classify_download_error(result.get("note", "")) if result["outcome"] == "failed" else ""


def interval(good: int, total: int) -> str:
    """Rate with its 95 % interval (Wilson), because a hundred links are a small sample."""
    if not total:
        return "none"
    z, rate = 1.96, good / total
    middle = (rate + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return f"{good} of {total} = {rate:.1%} (95 % interval {max(0, middle - half):.0%} to {min(1, middle + half):.0%})"


def report(links: Path, results: Path, against: Path | None) -> int:
    rows, got = read_list(links), read_results(results)
    if {result["list"] for result in got.values()} - {digest(links)}:
        raise SystemExit("The results belong to another list, or the list was changed after the run.")
    rated = [(site, link, length, got.get(link, {"outcome": "not tried"})) for site, link, length in rows]
    print(f"List: {len(rows)} links, SHA-256 {digest(links)}")
    print(f"reel-lens: {', '.join(sorted({r['version'] for r in got.values() if 'version' in r})) or 'unknown'}")
    waits = ", ".join(str(wait) for wait in sorted({r["reply_seconds"] for r in got.values() if "reply_seconds" in r}))
    print(f"Seconds each answer could take (REEL_LENS_REPLY_SECONDS): {waits or 'unknown'}\n")
    print("| Site | " + " | ".join(OUTCOMES) + " |\n|---" + "|---:" * len(OUTCOMES) + "|")
    for site in dict.fromkeys(site for site, *_ in rows):
        counts = Counter(result["outcome"] for name, _, _, result in rated if name == site)
        print(f"| {site} | " + " | ".join(str(counts[name]) for name in OUTCOMES) + " |")
    counts = Counter(result["outcome"] for *_, result in rated)
    print("| all | " + " | ".join(str(counts[name]) for name in OUTCOMES) + " |\n")
    public = [item for item in rated if kind(item[3]) not in NOT_PUBLIC]
    for label, items in (("All links", rated), ("Without videos the site does not show to everyone", public)):
        complete = sum(result["outcome"] == "complete" for *_, result in items)
        useful = complete + sum(result["outcome"] == "partial" for *_, result in items)
        print(f"{label}: complete {interval(complete, len(items))}; complete or partial {interval(useful, len(items))}")
    first = sum(result["outcome"] == "complete" and not result.get("recovered") for *_, result in rated)
    print(f"Complete at the first try: {interval(first, len(rated))}")
    print(f"Refused because of this network (robot check, too many requests): {sum(kind(r) in REFUSED_HERE for *_, r in rated)}")
    times = sorted(result["took"] for *_, result in rated if result["outcome"] in ("complete", "partial") and "took" in result)
    if times:
        p95 = times[math.ceil(0.95 * len(times)) - 1]
        print(f"Seconds per answer: mean {statistics.mean(times):.1f}, median {statistics.median(times):.1f}, 95 % within {p95:.1f}")
    memory = [result["memory"] for *_, result in rated if result.get("memory")]
    if memory:
        print(f"Most memory: {max(memory)} MB")
    # An answer about the wrong video or a cut one looks like a success, so the length is compared.
    odd = [
        (site, link, length, result["length"])
        for site, link, length, result in rated
        if length and result.get("length") and abs(length - result["length"]) > max(2, 0.05 * length)
    ]
    print(f"\nLength differs from the list's: {len(odd)}")
    for site, link, length, seen in odd:
        print(f"- {site} {link}: {seen:g} s instead of {length:g} s")
    print("\nNot complete:")
    for site, link, _, result in rated:
        if result["outcome"] != "complete":
            note = " ".join(result.get("note", "").split())[:300]
            print(f"- {result['outcome']} {kind(result)} {site} {link}: {note}")
    if against:
        before = read_results(against)
        if {result["list"] for result in before.values()} - {digest(links)}:
            raise SystemExit(f"{against} belongs to another list.")
        print(f"\nChanged since {against.name}:")
        for site, link, _, result in rated:
            older = before.get(link, {"outcome": "not tried"})["outcome"]
            if older != result["outcome"]:
                print(f"- {older} -> {result['outcome']}: {site} {link}")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["one"]:
        one(argv[1], Path(argv[2]), float(argv[3]))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("pick")
    sub.add_argument("links", type=Path)
    sub.add_argument("--also", type=Path)
    sub = commands.add_parser("run")
    sub.add_argument("links", type=Path)
    sub.add_argument("results", type=Path)
    sub.add_argument("--with", dest="python", default=shlex.join([sys.executable]))
    sub.add_argument("--limit", type=float, default=LIMIT_S, help="seconds for one link")
    sub.add_argument("--pause", type=float, default=5, help="seconds between two links")
    sub = commands.add_parser("report")
    sub.add_argument("links", type=Path)
    sub.add_argument("results", type=Path)
    sub.add_argument("--against", type=Path)
    args = parser.parse_args(argv)
    if args.command == "pick":
        return pick(args.links, args.also)
    if args.command == "run":
        return run(args.links, args.results, shlex.split(args.python), args.limit, args.pause)
    return report(args.links, args.results, args.against)


if __name__ == "__main__":
    if sys.argv[1:] and sys.argv[1].isdecimal():  # in the place of reel_lens.loader, whose argument is a number
        from reel_lens import loader

        show_attempts()
        loader.main()
    sys.exit(main(sys.argv[1:]))
