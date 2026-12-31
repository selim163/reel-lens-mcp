"""reel-lens: a local MCP server that lets Claude watch videos."""

import os

# onnxruntime, which faster-whisper finds speech with, reports to Microsoft from version 1.29 on
# (measured on Linux and on a Mac with Apple silicon): what computer it is, two numbers to
# recognize it by, at times how long the sound was and, on Linux, the path of the Python program,
# which usually names the user. It reads this variable once, when it is loaded, so it stands here:
# this file runs before any other part of reel-lens, in every process, and the programs they start
# inherit it. It is set whatever the user's environment says. tests/test_telemetry.py checks it
# where CI would hide the reports.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

__version__ = "0.6.0"

# Added to the error where somebody imports the server without its parts, which the command fetches by itself.
IMPORT = 'reel-lens-mcp alone has only its command. To import reel_lens elsewhere: pip install "reel-lens-mcp[full]"'

# The Python that every start command asks uv for: `uvx --python=3.13 reel-lens-mcp`, the ChatGPT
# plugin, the Claude Desktop extension and the MCP Registry entry. Without it, uv takes the newest
# Python it can find or download, and a dependency may have no wheels for it yet (onnxruntime had
# none for 3.15). 3.13 is what CI tests, and it also has wheels for Intel Macs and macOS 13, which
# 3.14 lacks. scripts/check_python_support.py shows which Python versions resolve where.
PYTHON = "3.13"
