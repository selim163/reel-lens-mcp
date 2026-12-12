"""A missing diagnostic stream must not put log lines on the MCP transport."""

import io
import sys

import pytest

from reel_lens.log import log


@pytest.mark.parametrize("stream", ["missing", "stdout", "closed", "broken"])
def test_unavailable_stderr_leaves_stdout_empty(stream, monkeypatch):
    flushed = []

    class BrokenPipe(io.StringIO):
        def flush(self):
            flushed.append(True)
            raise BrokenPipeError

    output = io.StringIO()
    closed = io.StringIO()
    closed.close()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", output)
        patch.setattr(sys, "stderr", {
            "missing": None, "stdout": output, "closed": closed, "broken": BrokenPipe(),
        }[stream])
        log("using evenly spaced frames")
    assert output.getvalue() == ""
    if stream == "broken":
        assert flushed


def test_a_working_stderr_still_gets_the_source_and_message(capsys):
    log("using evenly spaced frames", "video")
    out, err = capsys.readouterr()
    assert out == ""
    assert err == "[video] using evenly spaced frames\n"
