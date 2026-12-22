# 2026-12-22, address rule

Nothing yt-dlp fetches leads into the user's own network, unless the user names a server of their own.

## What it does

- `addresses.py` holds an audit hook (PEP 578). Python raises an event with the real address before each connection and another one before each request, also for redirects, segments and keys. Only what runs inside yt-dlp is looked at, so a Whisper model from a server in a company network still loads. It does not depend on yt-dlp's functions, which the extension updates by itself.
- Not let through: this computer, private, link-local, shared (100.64.0.0/10) and multicast addresses, in IPv4, in IPv6 and in IPv6 forms that hold an IPv4 address, in every spelling.
- The user's proxy may be in the own network or on this computer. What it is asked for is checked by what is written there: addresses, names without a dot, endings such as `.local`, `.lan` or `fritz.box`, and names with characters no server has.
- ffmpeg, which fetches a few streams for yt-dlp, gets a small proxy of ours with a password. It checks each connection and hands over to the user's proxy. ffmpeg may open HTTP and HTTPS only, and reads no lists (HLS, DASH), except for a part of a video that comes as one, at the four sites yt-dlp has parts cut out at (YouTube clips, onsen.ag, omny.fm, digiview.ca). They are named in the code, and a test fails when yt-dlp gets a fifth. Other programs are not started when an address is among their arguments.
- `REEL_LENS_LOCAL_SERVERS` lets servers of the user through: addresses, names, networks (`192.168.1.0/24`) or whole links, separated by commas or spaces. `all` switches the rule off. The message names the setting and the address, and tells the AI not to suggest it because a page asks for it. For 0.0.0.0, the answer of a DNS filter such as Pi-hole, it names the filter instead, because the setting would not help.
- Later versions of yt-dlp: only a refusal needs yt-dlp's `TransportError`, so a change there costs no download. If yt-dlp gets an answer that no event told of, the log says so once, and from then on the first address of each request is looked up and checked.
- The tests' own servers are on 127.0.0.1, so `conftest.py` allows that address; `test_addresses.py` uses 127.0.0.2 (::1 on a Mac) as the forbidden side.

## What no longer works

- Videos from the user's own servers, until the setting names them.
- HLS encrypted with something else than AES-128 (SAMPLE-AES without DRM). yt-dlp leaves it to ffmpeg, which would have to read the list. The message says so. The same happens with AES-128 if pycryptodomex is missing, which `yt-dlp[default]` brings.

## Checked

- 186 tests in `test_addresses.py`. Each way out has one in which the server inside must not see a request. 113 deliberate faults, one at a time: all caught.
- An HLS video with its key in the list, the same as a part cut out by ffmpeg, and a part of an mp4: all load.
- The hook costs about 0.3 µs per event; opening 20,000 files took 0.107 s instead of 0.102 s.
- Whole suite on Linux with Python 3.13: 2,510 passed, 11 skipped. With the oldest allowed versions (Python 3.11, yt-dlp 2026.7.4): the same.

## Not tested

- Windows and macOS: CI has to show that. On Windows the arguments of a program come as one string, which the tests imitate.
- A real VPN, a real SOCKS proxy, sites behind a company filter.

## Open

- `server.json` and `extension/manifest.json` have the new setting, which is the maintainer's merge. CLAUDE.md and AGENTS.md lack `addresses.py` in their lists of files.
- The READMEs' new table row is translated by the builder; no native speaker has read it.
