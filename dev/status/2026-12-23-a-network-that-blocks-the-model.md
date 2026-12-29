# 2026-12-23, a network that blocks the model

A proxy that doesn't allow Hugging Face answers the request for a connection with HTTP 403. `models.py` took that for a connection that keeps dropping: twelve tries within a second, then "The connection to Hugging Face is too slow or keeps dropping", in 0.5.2 too. For a model that isn't in our own list it asked once and advised to check the internet connection.

- Now the download ends at the first such answer. The message says that the network doesn't allow it, and names huggingface.co and *.hf.co, or the server `HF_ENDPOINT` names. When that one sends the files on to a server elsewhere and the network refuses that, the log names it. The question to PyPI for a newer reel-lens goes the same way and is not told of a model. The files come from servers under both domains, whose names have changed several times (Hugging Face's forum and Cloudera's list for closed networks, read 2026-12-23), so no single ones are named.
- HTTP 407 (the proxy wants a user name and a password) gets its own advice. Every other 4xx answer counts as a refusal except 404, 408, 425 and 429. With 404 Privoxy says that it found no address for the name (read in reports of its users).
- 5xx answers of a proxy are tried again as before, because the proxy may not have reached the server just then.
- The text a proxy sends with its answer never gets into the message.

Not covered: a network that opens the connection with a certificate of its own and answers 403 inside it. That looks like an answer of Hugging Face and says so, after one try.
