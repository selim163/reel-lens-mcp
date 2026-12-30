"""Does to_image() give the same picture with swscale's own threads as without? (PyAV issue 2431)"""
import sys

import av
import numpy as np

bad = {}
rng = np.random.default_rng(1)
for fmt in ("yuv420p", "yuvj420p", "yuv422p", "yuv444p", "yuv420p10le", "nv12"):
    for w in list(range(162, 194, 1)) + [360, 540, 576, 606, 608, 716, 1078, 1082, 1084, 1088, 1090]:
        for h in (144, 720):
            if fmt != "yuv444p" and w % 2: continue
            f = av.VideoFrame(w, h, fmt)
            for p in f.planes:
                p.update(rng.integers(0, 200 if "10" not in fmt else 3, p.buffer_size, dtype=np.uint8).tobytes())
            one = np.asarray(f.to_image(threads=1)).astype(int); auto = np.asarray(f.to_image()).astype(int)
            four = np.asarray(f.to_image(threads=4)).astype(int)
            for n, x in (("auto", auto), ("4", four)):
                d = np.abs(one - x).max(axis=2)
                if d.max(): bad[fmt, w, h, n] = (int((d > 0).sum()), int(d.max()), sorted({int(c) for c in np.nonzero(d)[1]})[:10], sorted({int(c) for c in np.nonzero(d)[0]})[:6])
print(av.__version__, len(bad), "different")
for k, v in list(bad.items())[:12]: print(k, v)
sys.exit(1 if bad else 0)
