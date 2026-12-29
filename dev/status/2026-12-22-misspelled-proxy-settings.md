# 2026-12-22, misspelled proxy settings

From the review of the parts after 0.5.2. A `/`, `#` or `?` in the password of `HTTPS_PROXY` ends the address there, so a part of the password stands where the host and the port belong. requests, urllib and yt-dlp quote that part in their errors. yt-dlp does not wrap such an error, so `watch_video` ended in an exception it did not expect, and the MCP SDK wrote its traceback, with that part, to stderr: the log file of the AI app on this computer. The AI got only "Error executing tool". With a password that begins with digits and a `/` (`eva:12/…`), the user name counted as the host and the digits as the port; connecting to them failed as an ordinary proxy error, whose text named both to the AI.

- `proxy.py`: `unreadable_proxy()` says whether one of the settings yt-dlp and urllib go by (http, https, all, with the system's) holds no valid address, `PROXY_UNREADABLE` is the one message for it. It takes the place of the error `from None`, in `download._download_into`, `download.site_reader` and `models._open`, and stands in the `--doctor` report.
- The check runs after a failure, never before a request. urllib reads a `/` in the password as it was meant, so the Whisper download works with such a setting and must go on working, and a wrong `HTTP_PROXY` does no harm to a link over HTTPS. An answer of the site (`HTTPError`) and a certificate error keep their own message.
- While a setting is misspelled, yt-dlp's own messages are left out of the log.
- A model download ends at once with this message instead of 12 attempts "kept stalling".
- Measured with 17 spellings before and after (`watch_video` and the model download): before, a part of the user name or password stood in the error or the log for 7 of them, now for none (apart from the case under Open). uv, whose messages the updater logs, names no part of the proxy setting in its errors (7 spellings, uv 0.13).
- Tests: `test_proxy.py`, with the real server over stdio for its log; 17 of them fail on the code before. Also run on Python 3.11 and 3.14 and with a Windows Python 3.13 under Wine. 28 deliberate errors, all caught after three gaps in the tests were closed.

## After the review

The first version listed the characters that end an address early and missed the backslash (`eva:12\rest`, and `DOMAIN\eva` as companies write user names: yt-dlp takes `DOMAIN` for the host), and eight characters Python counts as one of `/ # ? @ :`, such as the full-width slash, whose error quotes the whole address.

- The answer to the AI no longer rests on such a list. With any proxy set, `_download_into` gives only reel-lens's own advice for a connection that failed (`CONNECTION_KINDS`), and the number of the proxy's HTTP answer. Before, yt-dlp's words also named the host of every proxy that was down, such as one in a company's network.
- `unreadable_proxy()` now only decides on the more helpful message and on what yt-dlp may write to the log. It takes the backslash as the end of an address and asks `urlsplit` as well. Measured with every character up to U+20000 in five spellings: whatever it calls valid, urllib3, urllib, `urlsplit` and yt-dlp's SOCKS code read as the same host and port. The reviewer's test (52 characters, 9 spellings, videos and models) finds nothing in the answer or the log any more.
- 27 of the tests, new or changed, fail on the first version; 11 more deliberate errors, all caught after five gaps in the tests were closed.
- 57 unusual spellings against a real proxy on this computer: all that worked still work. Three rare ones that work count as invalid (`//eva:…@host` without `http:`, an `@` in a path behind the host, a leading zero that makes the port six digits long); that shows only once a connection fails.

## Open

- `http://eva:4821` with the host left out, or a single word, looks like a host. The AI does not see it, but the log on this computer names it as the host.
- A second, unused setting that is misspelled gets the blame when a link fails for another reason. It is wrong all the same.
- Not tested: proxy settings of Windows and macOS themselves (registry, System Settings); only environment variables.
