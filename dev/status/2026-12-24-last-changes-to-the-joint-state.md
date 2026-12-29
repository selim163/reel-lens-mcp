# 2026-12-24, last changes to the joint state

- What: three changes after the closing check of the joint state. `scripts/check_mcpb.py` now also starts the process that downloads (`reel_lens/loader.py`) in the extension's environment: without it no link opens, and until now nothing said so before a release. Damaged files: see `2026-12-24-damaged-files-with-several-decoders.md`. The changelog names what three hours of talk take on a slower computer too.
- Checked (Linux, uv 0.11.32): the extension built from this state passes, and with a wheel whose process ends at once the check is red.
- Measured on another computer of the same kind (4 cores): the recording of three hours took 1061 s, 11 calls and 2626 MB of memory instead of 14 minutes and eight calls. Such computers differ by up to half in their pace.
- Not tested: Windows and macOS.
