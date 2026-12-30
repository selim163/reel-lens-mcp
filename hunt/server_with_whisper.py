"""The server of reel-lens in a process with Whisper: it has just listened, or (`busy`) is still at it when the app closes."""
import sys
import threading

import numpy as np

from reel_lens import server, transcribe
from reel_lens.config import Settings


begun = threading.Event()


def listen(seconds):
    t = np.arange(16000 * seconds) / 16000
    sound = (0.3 * np.sign(np.sin(2 * np.pi * 140 * t)) * np.sin(2 * np.pi * 3 * t)).astype(np.float32)
    lines, _ = transcribe._model(Settings.from_env()).transcribe(sound, language="en")
    print("Whisper begins", file=sys.stderr, flush=True)
    begun.set()
    print("Whisper listened,", len(list(lines)), "lines", file=sys.stderr, flush=True)


if __name__ == "__main__":
    busy = sys.argv[1:] == ["busy"]
    del sys.argv[1:]
    if busy:  # a thread like the one of background.py
        threading.Thread(target=listen, args=(1800,), daemon=True).start()
        begun.wait(120)
    else:
        listen(4)
    server.main()
