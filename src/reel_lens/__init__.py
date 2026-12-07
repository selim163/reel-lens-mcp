"""reel-lens: a local MCP server that lets Claude watch videos."""

__version__ = "0.4.0"

# The Python that every start command asks uv for: `uvx --python=3.13 reel-lens-mcp`, the ChatGPT
# plugin, the Claude Desktop extension and the MCP Registry entry. Without it, uv takes the newest
# Python it can find or download, and a dependency may have no wheels for it yet (onnxruntime had
# none for 3.15). 3.13 is what CI tests, and it also has wheels for Intel Macs and macOS 13, which
# 3.14 lacks. scripts/check_python_support.py shows which Python versions resolve where.
PYTHON = "3.13"
