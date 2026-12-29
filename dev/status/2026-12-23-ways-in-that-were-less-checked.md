# 2026-12-23, ways in that were less checked

A search through our own code for ways a video, a page or its subtitles could do harm, where earlier checks had looked least. Everything was tried with self-made files and servers on this computer. Each new test fails without its change.

- `download.py`: `id_of_one_site` asks whether the extractor belongs to one site. Where it doesn't (PeerTube, Mediasite), and for the ten extractors that only read a player inside other pages, such as ElementorEmbed, the link goes into the file's name besides the id. The cost: the same PeerTube video opened by another link is loaded again.
- `frames.py`: MPEG-1 and MPEG-2 are decoded with FFmpeg's threads for pictures only. FFmpeg 8.1.4, 9.0.3 and 9.1 handle those for slices more safely. 20 seconds of Full HD take 0.79 instead of 0.47 s.
- `pyproject.toml`: `av>=19.1` from Python 3.12 on (FFmpeg 9.1). The Claude Desktop extension updates only yt-dlp by itself, so without a higher floor an installation keeps the PyAV of its first day (tried: uv moves 19.0.2 to 19.1.0 with it, and leaves it without). PyAV has nothing newer than 18.1.1 for Python 3.11.
- `subtitles.py`: words are compared in small pieces of the text, which takes little memory. 20,000 made-up texts give the same words as before.
- `config.py`: the default cache is for its user only (0700) on macOS and Linux.
- `report.py`, `server.py`: Unicode's tag characters, which no app shows and an AI reads, are left out of every answer but for the flags of England, Scotland and Wales, and the upload date is shown only as eight digits.
- `extras.py`, `photos.py`: a picture is checked before it is decoded, and a JPEG of more than 100 passes is refused; a usual one has about ten.

Looked at without a finding: chapters, music and place, links to a moment, numbers a site sends, subtitles with impossible times, sound of NaN and infinity, the error texts of FFmpeg, the update of yt-dlp, `setup chatgpt`, `--doctor`, `--clear-cache`, the sounds, and every regular expression in `src/` against long texts made of its own parts.

Open:

- Not tried on Windows and macOS.
