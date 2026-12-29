"""Colours of HDR videos, as many phones record them by default, for a picture any program shows right.

HDR stores brightness in a scale of its own (HLG or PQ) and stronger primary colours (BT.2020). Taken as ordinary RGB,
white became grey and red became brown: 25 to 47 of 255 levels off on average, up to 108.
"""

from __future__ import annotations

import functools

PQ, HLG = 16, 18  # AVColorTransferCharacteristic: SMPTE ST 2084 and ARIB STD-B67
BT2020 = 9  # AVColorPrimaries
WHITE = 203.0  # nits of white paper or a white page in HDR (ITU-R BT.2408); a lamp or the sky is brighter
HLG_PEAK = 1000.0
# Up to this share of white, light stays as it is. What is brighter is squeezed into the rest, so that a bright sky keeps
# its clouds instead of becoming one white area.
KNEE = 0.8
BEND = 4.55  # makes the curve go on at the knee without a corner, and reach full white at HLG_PEAK
TO_BT709 = [[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]]


@functools.cache
def _steps(curve: int):
    """For each of the 256 steps of a stored colour: its light in nits (PQ), or the camera's light from 0 to 1 (HLG)."""
    import numpy as np

    signal = np.arange(256) / 255
    if curve == PQ:
        root = signal ** (1 / 78.84375)
        light = 10_000 * (np.maximum(root - 0.8359375, 0) / (18.8515625 - 18.6875 * root)) ** (1 / 0.1593017578125)
    else:
        light = np.where(signal <= 0.5, signal**2 / 3, (np.exp((signal - 0.55991073) / 0.17883277) + 0.28466892) / 12)
    return light.astype(np.float32)


def _converted(stored, curve: int, wide: bool):
    """sRGB from the RGB an HDR video stores, both as uint8."""
    import numpy as np

    light = _steps(curve)[stored]
    if curve == HLG:
        brightness = light @ np.array([0.2627, 0.6780, 0.0593], dtype=np.float32)
        light *= HLG_PEAK * np.maximum(brightness, 1e-6)[..., None] ** 0.2
    light /= WHITE
    if wide:
        light = np.maximum(light @ np.array(TO_BT709, dtype=np.float32).T, 0)
    # One factor for all three colours keeps the hue.
    most = light.max(axis=-1, keepdims=True)
    over = np.maximum(most - KNEE, 0) / (1 - KNEE)
    squeezed = KNEE + (1 - KNEE) * np.log1p(BEND * over) / BEND
    light *= np.where(over > 0, squeezed / np.maximum(most, 1e-6), 1)
    srgb = np.where(light <= 0.0031308, 12.92 * light, 1.055 * np.maximum(light, 1e-6) ** (1 / 2.4) - 0.055)
    return (np.clip(srgb, 0, 1) * 255 + 0.5).astype(np.uint8)


def as_ordinary(image, frame):
    """`image`, made from the decoded `frame`, with ordinary colours if the frame is HDR."""
    curve = getattr(frame, "color_trc", None)  # known to PyAV 17 and newer
    if curve not in (PQ, HLG):
        return image
    import numpy as np
    from PIL import Image

    return Image.fromarray(_converted(np.asarray(image), int(curve), frame.color_primaries == BT2020))
