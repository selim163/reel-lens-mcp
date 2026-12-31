"""The `reel-lens-mcp` command: answers the AI app at once and fetches the large parts of the server meanwhile.

Before, uvx downloaded about 250 MB before the first word of reel-lens. Claude Code waits 30 s for that and Claude
Desktop 60, so with 10 Mbit/s all of six first starts failed, and with 25 only the third one did not (December 2026).

Now uvx installs reel-lens alone, without any other package, and this command starts within a second. It tells the app
who it is and which tools it has (greeting.py), fetches the rest (parts.py), starts the real server with it and from then
on only passes on what the app and the server say, byte for byte. A tool that is called before that waits as long as any
call may take; then the AI hears how far the download is and calls again.

Where all parts are installed already (pip with the extra `full`, the Claude Desktop extension, a checkout), there is
nothing to wait for, and the server runs right here.

Standard library only.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Any, BinaryIO

from . import parts
from .greeting import Greeting, modern_version, params_of
from .log import log
from .programs import leave_out_working_folder
from .terminal import WAITING, command_line, stdin_is_terminal

SERVE = "from reel_lens.server import main; main()"
RETRY_S = 60.0  # after a failed download, twice as long after each further one, unless a call comes first
SOONER = 12  # so many times shorter are these breaks while a call waits for its answer
LONGEST_RETRY_S = 900.0
NOT_YET = -32000  # the code for an answer other than a tool's


def main() -> None:
    if parts.here():
        from .server import main as serve

        return serve()
    leave_out_working_folder()  # before anything is looked up
    args = sys.argv[1:]
    if args[:1] == ["setup"]:
        from .installer import main as setup

        raise SystemExit(setup(args[1:]))
    if args and args[0] not in ("--doctor", "--clear-cache"):
        raise SystemExit(command_line(args))
    raise SystemExit(_whole(args) if args else serve_app())


def _command(python: str, args: list[str]) -> list[str]:
    return [python, "-P", "-c", SERVE, *args]


def _whole(args: list[str]) -> int:
    """For a person at a terminal: fetch the parts, then do in the whole reel-lens what `args` ask for."""
    python, why = parts.fetch(log)
    if python is None:
        log(f"the parts of reel-lens are missing: {why}")
        return 1
    return subprocess.run(_command(python, args), check=False).returncode


def _read(line: bytes) -> dict[str, Any]:
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        return {}
    return message if isinstance(message, dict) else {}


@dataclass
class Held:
    """What the app has sent and only the server can answer."""

    line: bytes
    message: dict[str, Any]
    timer: threading.Timer | None = None


class Starter:
    """Stands between the app and the server."""

    def __init__(self, out: BinaryIO, hold_s: float):
        self.out, self.hold_s = out, hold_s
        self.lock = threading.RLock()
        self.greeting = Greeting()
        self.server: subprocess.Popen | None = None  # once it has everything the app said before
        self.hello = self.ready = b""  # what an older app opens with; answered here, so the server must hear it again
        self.held: dict[int, Held] = {}
        self.count = 0
        self.heard = self.closed = False
        self.why = ""  # the parts are not here, and nothing is being done about it right now
        self.before = ""  # why the attempt before the present one failed
        self.again = threading.Event()
        self.code = 0
        self.worker = threading.Thread(target=self._work, name="parts and server", daemon=True)

    # --- What the app says -----------------------------------------------------------------------

    def from_app(self, line: bytes) -> None:
        with self.lock:
            self.heard = True
            if self.server is not None:
                return self._to_server(self.server, line)
            message = _read(line)
            if message.get("method") == "notifications/cancelled":
                return self._cancel(params_of(message).get("requestId"))
            if message.get("method") == "notifications/initialized" and self.hello:
                self.ready = line
                return None
            answer = self.greeting.answer(message)
            if answer is None:
                return self._hold(line, message)
            if message["method"] == "initialize":
                self.hello = line
            return self._answer(message, answer)

    def _hold(self, line: bytes, message: dict[str, Any]) -> None:
        self.count += 1
        held = self.held[self.count] = Held(line, message)
        # A subscription is a request that stays open for as long as the app likes.
        if "id" in message and message.get("method") != "subscriptions/listen":
            held.timer = threading.Timer(self.hold_s, self._not_yet, (self.count,))
            held.timer.daemon = True
            held.timer.start()
            self.again.set()  # somebody wants to use it: no waiting for the next attempt

    def _cancel(self, request: object) -> None:
        for number, held in list(self.held.items()):
            if held.message.get("id") == request and "id" in held.message:
                self._release(number)

    def _release(self, number: int) -> Held | None:
        held = self.held.pop(number, None)
        if held is not None and held.timer is not None:
            held.timer.cancel()
        return held

    def _not_yet(self, number: int) -> None:
        with self.lock:
            held = self._release(number)
            if held is None:
                return
            text = self._how_far()
            if held.message.get("method") != "tools/call":
                return self._answer(held.message, {"error": {"code": NOT_YET, "message": text}})
            result = {"content": [{"type": "text", "text": text}], "isError": True}
            if modern_version(held.message) is not None:
                result["resultType"] = "complete"
            return self._answer(held.message, {"result": result})

    def _how_far(self) -> str:
        """For the AI: what is going on, and what to do."""
        again = f"Then make the same call again: it waits up to {self.hold_s:.0f} s and goes on as soon as everything is here."
        if self.why:
            return (
                f"reel-lens could not download the parts it needs: {self.why}\n"
                f"Tell the user. reel-lens tries again by itself. {again}"
            )
        now = parts.progress(parts.said())
        far = f"The download began {now.seconds:.0f} s ago."
        if now.sizes:
            far = f"So far {now.here_mb:.0f} of about {now.all_mb:.0f} MB are here, after {now.seconds:.0f} s."
        if self.before:
            far += f" This is a new attempt; the one before failed: {self.before}"
        return (
            "reel-lens is still being set up: at the first start, and now and then after an update, it downloads the "
            f"parts it needs. {far}\nTell the user that this is needed only once. {again}"
        )

    def _answer(self, message: dict[str, Any], answer: dict[str, Any]) -> None:
        # ASCII, so that an id with half a character in it can be sent back.
        self._say(json.dumps({"jsonrpc": "2.0", "id": message["id"], **answer}, separators=(",", ":")).encode() + b"\n")

    def _say(self, data: bytes) -> None:
        try:
            self.out.write(data)
            self.out.flush()
        except (OSError, ValueError):
            pass  # the app has gone; the end of its input says so too

    # --- The parts and the server ---------------------------------------------------------------

    def _work(self) -> None:
        try:
            self.code = self._run()
        except Exception as exc:
            log(f"reel-lens could not start its server: {exc!r}")
            self.code = 1
        with self.lock:
            if self.closed:
                return
        sys.stderr.flush()
        os._exit(self.code)  # the app waits for a word on stdout and must see that none will come

    def _run(self) -> int:
        wait = RETRY_S
        while True:
            with self.lock:
                self.before, self.why = self.why, ""
            python, why = parts.fetch(lambda line: log(line, "uv"))
            if python is None:
                log(f"the parts of reel-lens are missing: {why}")
            if self.closed:
                return 0 if python else 1
            if python is not None:
                break
            with self.lock:
                self.why = why
                self.again.clear()
                waiting = any(held.timer for held in self.held.values())
            self.again.wait(wait / SOONER if waiting else wait)
            wait = min(2 * wait, LONGEST_RETRY_S)
        server = subprocess.Popen(
            _command(python, []), stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=parts.flags()
        )
        self._hand_over(server)
        while data := server.stdout.read1(1 << 16):
            self._say(data)
        code = server.wait()
        return code if code >= 0 else 128 - code  # ended by a signal: as a shell and uv say it

    def _hand_over(self, server: subprocess.Popen) -> None:
        """Tell the server all the app has said, and leave the rest to the two of them."""
        introduced = False
        while True:
            with self.lock:
                if introduced or not self.hello:
                    if self.ready:
                        self._to_server(server, self.ready)
                    for number in list(self.held):
                        self._to_server(server, self._release(number).line)
                    self.server = server
                    if self.closed:
                        self._close(server)
                    return
            # Without the lock: until the server is there, an app may ask for more.
            self._to_server(server, self.hello)
            number = _read(self.hello).get("id")
            for line in iter(server.stdout.readline, b""):
                reply = _read(line)
                if reply.get("id") == number and ("result" in reply or "error" in reply):
                    break
                self._say(line)
            introduced = True

    @staticmethod
    def _to_server(server: subprocess.Popen, line: bytes) -> None:
        try:
            server.stdin.write(line)
            server.stdin.flush()
        except (OSError, ValueError):
            pass  # it has ended, and its stdout says so

    @staticmethod
    def _close(server: subprocess.Popen) -> None:
        try:
            server.stdin.close()
        except OSError:
            pass

    # --- The end --------------------------------------------------------------------------------

    def app_has_gone(self) -> int:
        """Its input has ended. The server then ends by itself. A download goes on, for the next start; where nothing was
        said at all (`reel-lens-mcp < /dev/null`), somebody only wants it to be done, and it ends when it is."""
        with self.lock:
            self.closed = True
            self.again.set()
            if self.server is not None:
                self._close(self.server)
            elif self.heard:
                return 0
        self.worker.join()
        return self.code

    def end(self, number: int, frame: object) -> None:
        """A signal that ends this process ends the server too, whatever it is doing."""
        if self.server is not None:
            self.server.kill()
        os._exit(128 + number)


def serve_app() -> int:
    from .config import REPLY_SECONDS, Settings

    try:
        hold_s = Settings.from_env().reply_seconds
    except ValueError:
        hold_s = REPLY_SECONDS  # the server says what is wrong with the settings
    starter = Starter(sys.stdout.buffer, hold_s)
    if stdin_is_terminal():
        log(WAITING)
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), starter.end)
    starter.worker.start()
    if sys.stdin is not None:
        for line in iter(sys.stdin.buffer.readline, b""):
            starter.from_app(line)
    return starter.app_has_gone()


if __name__ == "__main__":
    main()
