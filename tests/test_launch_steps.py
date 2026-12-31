"""reel_lens.launch, step by step: what happens to each word of the app until the server is there. The whole with uv and
real processes: test_first_start.py."""

from __future__ import annotations

import io
import json
import signal
import subprocess
import sys
import threading
import time

import pytest

from reel_lens import launch, parts, terminal
from reel_lens.config import REPLY_SECONDS
from reel_lens.greeting import META

MODERN = {"_meta": {f"{META}protocolVersion": "2026-07-28", f"{META}clientInfo": {}, f"{META}clientCapabilities": {}}}
ECHO = """
import json, sys
for line in sys.stdin.buffer:
    message = json.loads(line)
    if message.get("method") == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message"}), flush=True)
    print(json.dumps({"jsonrpc": "2.0", "id": message.get("id"), "result": {"got": message}}), flush=True)
"""


class Out(io.BytesIO):
    """The app's end of stdout."""

    def lines(self) -> list[dict]:
        return [json.loads(line) for line in self.getvalue().splitlines()]

    def wait(self, count: int) -> list[dict]:
        end = time.monotonic() + 20
        while len(self.lines()) < count:
            assert time.monotonic() < end, self.lines()
            time.sleep(0.01)
        return self.lines()


@pytest.fixture
def ended(monkeypatch):
    codes = []
    monkeypatch.setattr(launch.os, "_exit", codes.append)
    return codes


@pytest.fixture
def start(monkeypatch, cache_env, ended):
    """A Starter whose parts come when `here` is set, and whose server says what it got."""
    here = threading.Event()
    starters = []

    def fetch(tell):
        assert here.wait(20)
        return sys.executable, ""

    monkeypatch.setattr(parts, "fetch", fetch)
    monkeypatch.setattr(launch, "SERVE", ECHO)

    def make(hold_s: float = 20) -> launch.Starter:
        starters.append(launch.Starter(Out(), hold_s))
        return starters[-1]

    make.here = here
    yield make
    here.set()
    for starter in starters:
        starter.closed = True
        if starter.server is not None:
            starter.server.kill()
            starter.worker.join(20)
            starter.server.stdin.close()
            starter.server.stdout.close()


def line(method: str, number: object = None, **params) -> bytes:
    message = {"jsonrpc": "2.0", "method": method, **({} if number is None else {"id": number}), "params": params}
    return json.dumps(message).encode() + b"\n"


HELLO = line("initialize", 0, protocolVersion="2025-11-25", capabilities={}, clientInfo={"name": "x"})
READY = line("notifications/initialized")


def test_the_server_hears_the_opening_first_and_the_app_gets_no_second_answer_to_it(start):
    one = start()
    for said in (HELLO, READY, line("tools/list", 1), line("tools/call", 2, name="watch_video"), line("prompts/get", 3)):
        one.from_app(said)
    assert [answer["id"] for answer in one.out.lines()] == [0, 1]
    one.worker.start()
    start.here.set()
    answers = one.out.wait(6)[2:]
    assert answers[0] == {"jsonrpc": "2.0", "method": "notifications/message"}, "what the server says on its own goes through"
    assert [answer["result"]["got"]["method"] for answer in answers[1:]] == ["notifications/initialized", "tools/call", "prompts/get"]
    one.from_app(line("tools/list", 4))
    assert one.out.wait(7)[-1]["result"]["got"]["id"] == 4, "from now on the server answers everything"


def test_an_app_that_opens_with_a_request_is_not_introduced(start):
    one = start()
    one.from_app(line("server/discover", 0, **MODERN))
    one.from_app(line("tools/call", 1, name="watch_video", **MODERN))
    one.worker.start()
    start.here.set()
    assert [answer["result"].get("got", {}).get("method") for answer in one.out.wait(2)] == [None, "tools/call"]


def test_a_cancelled_call_reaches_nobody(start):
    one = start(0.3)
    one.from_app(HELLO)
    one.from_app(line("tools/call", 1))
    one.from_app(line("notifications/cancelled", requestId=1))
    one.from_app(line("notifications/cancelled", requestId=[1]))
    time.sleep(0.6)
    assert not one.held and len(one.out.lines()) == 1


@pytest.mark.parametrize("params", [{}, MODERN])
def test_a_tool_call_that_waited_long_enough_hears_how_far_it_is(start, params):
    folder = parts._folder()
    (folder / parts.SAID).write_text(f"{time.time() - 30}\nDownloading av (28.3MiB)\nDownloading numpy (15.6MiB)\n Downloaded av\n")
    one = start(0.1)
    one.from_app(line("tools/call", "a", **params))
    (answer,) = one.out.wait(1)
    assert answer["id"] == "a" and answer["result"]["isError"] is True
    assert ("resultType" in answer["result"]) is bool(params)
    text = answer["result"]["content"][0]["text"]
    assert "So far 30 of about 46 MB are here, after 3" in text and "make the same call again" in text


def test_before_uv_names_a_file_the_time_is_told(start):
    one = start(0.1)
    one.from_app(line("tools/call", 1))
    assert "The download began 0 s ago." in one.out.wait(1)[0]["result"]["content"][0]["text"]


def test_another_request_that_waited_long_enough_gets_an_error(start):
    one = start(0.1)
    one.from_app(line("prompts/get", 1, name="bug_report"))
    error = one.out.wait(1)[0]["error"]
    assert error["code"] == launch.NOT_YET and "still being set up" in error["message"]


def test_a_subscription_waits_for_the_server_without_a_limit(start):
    one = start(0.05)
    one.from_app(line("subscriptions/listen", 1))
    time.sleep(0.3)
    assert len(one.held) == 1 and not one.out.lines()


@pytest.mark.parametrize("said", [b"\n", b"no json\n", b"[1]\n", b"[" * 100_000 + b"\n", b'"x"\n', b"\xff\n"])
def test_what_is_no_message_is_left_to_the_server(start, said):
    one = start(0.05)
    one.from_app(said)
    assert [held.line for held in one.held.values()] == [said]


def test_an_id_with_half_a_character_comes_back_as_it_was(start):
    one = start()
    one.from_app(b'{"jsonrpc":"2.0","id":"\\ud83d","method":"initialize","params":{"protocolVersion":"2025-11-25"}}\n')
    assert one.out.lines()[0]["id"] == "\ud83d"


def test_after_a_failure_a_call_starts_the_next_attempt(start, monkeypatch, ended):
    came, tries = threading.Event(), []

    def fetch(tell):
        tries.append(time.monotonic())
        if len(tries) == 1:
            came.set()
            return None, "no network"
        return sys.executable, ""

    monkeypatch.setattr(parts, "fetch", fetch)
    one = start()
    one.from_app(HELLO)
    one.worker.start()
    assert came.wait(20)
    while not one.why:
        time.sleep(0.01)
    assert "could not download the parts it needs: no network" in one._how_far()
    one.from_app(line("tools/call", 1))
    assert one.out.wait(3)[-1]["id"] == 1 and len(tries) == 2


def test_while_a_new_attempt_is_under_way_it_is_told_and_not_the_old_failure(start, monkeypatch, ended):
    """On a slow line the AI heard for minutes that the download had failed, while the next one was well on its way."""
    under_way, tries = threading.Event(), []

    def fetch(tell):
        tries.append(1)
        if len(tries) == 1:
            return None, "connection reset"
        (parts._folder() / parts.SAID).write_text(f"{time.time()}\nDownloading av (28.3MiB)\n")
        under_way.set()
        assert start.here.wait(20)
        return sys.executable, ""

    monkeypatch.setattr(parts, "fetch", fetch)
    monkeypatch.setattr(launch, "RETRY_S", 0.01)
    one = start(0.1)
    one.worker.start()
    assert under_way.wait(20)
    one.from_app(line("tools/call", 1))
    text = one.out.wait(1)[0]["result"]["content"][0]["text"]
    assert "still being set up" in text and "So far 0 of about 30 MB" in text and "could not download" not in text
    assert "the one before failed: connection reset" in text


@pytest.mark.parametrize(("method", "breaks"), [("tools/call", [5, 10, 20]), ("subscriptions/listen", [60, 120, 240])])
def test_a_call_that_waits_gets_a_new_attempt_soon(start, monkeypatch, ended, method, breaks):
    """After a short cut the call that was waiting for the first attempt waited its whole time for nothing."""
    waits = []
    one = start()

    def wait(seconds):
        waits.append(seconds)
        one.closed = len(waits) == 3

    monkeypatch.setattr(parts, "fetch", lambda tell: (None, "connection reset"))
    monkeypatch.setattr(one.again, "wait", wait)
    one.from_app(line(method, 1))
    assert one._run() == 1 and waits == breaks


def test_failures_are_followed_by_ever_longer_breaks(start, monkeypatch, ended):
    waits = []
    one = start()

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 6:
            one.closed = True

    monkeypatch.setattr(parts, "fetch", lambda tell: (None, "no network"))
    monkeypatch.setattr(one.again, "wait", wait)
    assert one._run() == 1
    assert waits == [60, 120, 240, 480, 900, 900]


def test_a_download_without_an_app_ends_with_the_reason(start, monkeypatch, capsys, ended):
    """`reel-lens-mcp < /dev/null` ended with code 1 and without a word where the reason wasn't one of uv's own."""
    monkeypatch.setattr(parts, "fetch", lambda tell: (None, "pip can't add them there"))
    one = start()
    one.closed = True
    assert one._run() == 1
    assert capsys.readouterr().err.splitlines()[-1].endswith("parts of reel-lens are missing: pip can't add them there")


@pytest.mark.parametrize(("code", "shown"), [("import os; os._exit(3)", 3), ("import os, signal; os.kill(os.getpid(), 9)", 137)])
def test_the_code_of_the_server_is_that_of_the_command(start, monkeypatch, ended, code, shown):
    if shown == 137 and sys.platform == "win32":
        pytest.skip("Windows knows no signals")
    monkeypatch.setattr(launch, "SERVE", code)
    one = start()
    start.here.set()
    one.worker.start()
    one.worker.join(20)
    assert ended == [shown]


def test_a_server_that_cannot_start_is_told_and_ends_all(start, monkeypatch, ended, capsys):
    monkeypatch.setattr(parts, "fetch", lambda tell: ("/no/such/python", ""))
    one = start()
    one.worker.start()
    one.worker.join(20)
    assert ended == [1] and "could not start its server" in capsys.readouterr().err


def test_a_signal_ends_the_server_too(start, ended):
    one = start()
    start.here.set()
    one.worker.start()
    one.from_app(READY)
    one.out.wait(1)
    one.end(signal.SIGTERM, None)
    assert ended[0] == 128 + signal.SIGTERM
    assert one.server.wait(20)


def test_an_app_that_has_gone_is_no_error(start):
    one = start()
    one.out.close()
    one.from_app(HELLO)
    assert one.app_has_gone() == 0


def ends(one: launch.Starter) -> bool:
    one.worker.join(20)
    return not one.worker.is_alive()


def test_the_server_ends_when_the_app_goes(start, ended):
    one = start()
    start.here.set()
    one.worker.start()
    one.from_app(READY)
    one.out.wait(1)
    threading.Thread(target=one.app_has_gone, daemon=True).start()
    assert ends(one) and one.server.wait(20) == 0


def test_the_server_ends_when_the_app_goes_while_it_starts(start, monkeypatch, ended):
    """The app's input has ended before the server is known by which it could be told."""
    one, real = start(), subprocess.Popen

    def popen(*args, **options):
        server = real(*args, **options)
        threading.Thread(target=one.app_has_gone, daemon=True).start()
        while not one.closed:
            time.sleep(0.01)
        return server

    monkeypatch.setattr(launch.subprocess, "Popen", popen)
    start.here.set()
    one.worker.start()
    assert ends(one) and one.server.wait(20) == 0


@pytest.mark.parametrize(("said", "hold_s"), [("7", 7), ("soon", REPLY_SECONDS), ("", REPLY_SECONDS)])
def test_a_call_waits_as_long_as_the_user_has_set(monkeypatch, said, hold_s):
    def starter(out, hold_s):
        raise LookupError(hold_s)

    monkeypatch.setattr(launch, "Starter", starter)
    monkeypatch.setenv("REEL_LENS_REPLY_SECONDS", said)
    with pytest.raises(LookupError) as seen:
        launch.serve_app()
    assert seen.value.args == (hold_s,)


def test_the_command_as_a_whole(monkeypatch, start, capsys, ended):
    """serve_app reads stdin to its end; nothing was said, so it ends with the server."""
    monkeypatch.setattr(launch.sys, "stdin", io.TextIOWrapper(io.BytesIO(b"")))
    monkeypatch.setattr(launch.sys, "stdout", io.TextIOWrapper(io.BytesIO()))
    monkeypatch.setattr(launch.signal, "signal", lambda *args: None)
    monkeypatch.setattr(launch, "stdin_is_terminal", lambda: True)
    monkeypatch.setenv("REEL_LENS_REPLY_SECONDS", "soon")
    monkeypatch.setattr(launch, "SERVE", "")
    start.here.set()
    assert launch.serve_app() == 0
    assert terminal.WAITING in capsys.readouterr().err


# --- main ----------------------------------------------------------------------------------------


def run(monkeypatch, *args: str) -> object:
    done = []
    monkeypatch.setattr(launch, "leave_out_working_folder", lambda: done.append("rule"))
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp", *args])
    with pytest.raises(SystemExit) as end:
        launch.main()
    assert done == ["rule"], "Windows would look for uv in the working folder first"
    return end.value.code


@pytest.fixture
def without_parts(monkeypatch):
    monkeypatch.setattr(parts, "here", lambda: False)


def test_with_all_parts_the_server_runs_right_here(monkeypatch):
    from reel_lens import server

    monkeypatch.setattr(server, "main", lambda: "served")
    assert launch.main() == "served"


@pytest.mark.parametrize(("args", "code", "said"), [
    (("--version",), 0, "reel-lens-mcp "), (("--help",), 0, "usage:"), (("--nonsense",), 2, "unknown argument: --nonsense"),
])
def test_questions_about_the_command_need_no_parts(monkeypatch, without_parts, capsys, args, code, said):
    monkeypatch.setattr(parts, "fetch", lambda tell: pytest.fail("fetched"))
    assert run(monkeypatch, *args) == code
    out = capsys.readouterr()
    assert said in out.err and not out.out


def test_setup_needs_no_parts(monkeypatch, without_parts):
    from reel_lens import installer

    monkeypatch.setattr(installer, "main", lambda args: 7 if args == ["chatgpt", "--dry-run"] else 1)
    assert run(monkeypatch, "setup", "chatgpt", "--dry-run") == 7


def test_the_doctor_and_the_cleaning_get_them_first(monkeypatch, without_parts, capfd):
    monkeypatch.setattr(parts, "fetch", lambda tell: (sys.executable, ""))
    monkeypatch.setattr(launch, "SERVE", "import sys; sys.stderr.write(' '.join(sys.argv[1:])); raise SystemExit(5)")
    assert run(monkeypatch, "--doctor", "--network") == 5
    assert capfd.readouterr().err == "--doctor --network"
    monkeypatch.setattr(parts, "fetch", lambda tell: (None, "no network"))
    assert run(monkeypatch, "--clear-cache") == 1
    assert "the parts of reel-lens are missing: no network" in capfd.readouterr().err


def test_without_arguments_it_serves(monkeypatch, without_parts):
    monkeypatch.setattr(launch, "serve_app", lambda: 9)
    assert run(monkeypatch) == 9


def test_the_real_command_reaches_the_server():
    """What the starter runs once all parts are here."""
    done = subprocess.run(launch._command(sys.executable, ["--version"]), capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "") and done.stderr.startswith("reel-lens-mcp ")
