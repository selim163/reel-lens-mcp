# Security

Please **don't open a public issue** for security problems. Report them privately via
GitHub: *Security → Report a vulnerability* in this repository.

Include what you found, how to reproduce it and what an attacker could do with it.

Relevant areas: anything that lets a link or a file make reel-lens read or write outside its cache, run code, or leak cookies.

Note that yt-dlp, faster-whisper and PyAV are separate projects; problems inside them belong in their own repositories.

## Supported versions

Security fixes go into the newest release. Please check that the problem still occurs with it, or on `main`.

## What to expect

The aim is to reply to your report within five days. This is a target, not a guarantee. You'll hear how it goes until the problem is fixed, or why it isn't treated as a vulnerability. Fixes for real issues get priority. Reporters are credited in the advisory and the changelog unless they prefer to stay anonymous.

Research on your own computer, with your own files and accounts, is welcome. Please don't test against other people's accounts, content or devices.
