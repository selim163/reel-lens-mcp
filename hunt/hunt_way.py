"""pytest plugin of crash_hunt.py: HUNT_WAY=asis changes nothing, lock opens one video after the other, sws1 lets
swscale work without threads of its own, one uses a single decoder."""

import os
import threading

WAY = os.environ.get("HUNT_WAY", "asis")


def pytest_configure(config):
    if WAY == "asis":
        return
    import av

    from reel_lens import frames

    if WAY == "lock":
        opened, turn = av.open, threading.Lock()

        def in_turn(*args, **named):
            with turn:
                return opened(*args, **named)

        av.open = in_turn
    elif WAY == "sws1":
        shown = frames._display_image
        frames._display_image = lambda frame, image=None: shown(frame, image or frame.to_image(threads=1))
    elif WAY == "one":
        frames.DECODERS = 1
    else:
        raise ValueError(WAY)
