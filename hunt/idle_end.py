"""Python ends while a thread that anyio left idle wakes up: idle_end.py <video> <seconds until it wakes>"""
import sys

import anyio
import anyio._backends._asyncio as threads
import av
import numpy as np

import mcp.server  # noqa: F401  what the tests and the server have loaded too

pool = threads._threadpool  # new in anyio 4.17.0; before, such a thread ended with the call
pool.max_idle_time = float(sys.argv[2])


def look():
    with av.open(sys.argv[1]) as video:
        frames = []
        for frame in video.decode(video=0):
            frame.side_data  # noqa: B018  up to PyAV 19.0.0 this keeps the frame until the garbage collector comes
            frame.to_image()
            frames.append(frame)
            if len(frames) == 6:
                return


async def main():
    await anyio.to_thread.run_sync(look)


anyio.run(main)
np.dot(np.ones((300, 300)), np.ones((300, 300)))  # OpenBLAS has its threads then
