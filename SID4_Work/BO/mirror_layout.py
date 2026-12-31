"""Recognize the pair of voltage scales. No inference of voltage or commands."""

import cv2
import numpy as np


def identify(image):
    r, g, b = np.asarray(image.convert("RGB"), dtype=np.int16).transpose(2, 0, 1)

    def bands(primary, other):
        mask = (primary - other > 75) & (primary - g > 70) & (primary > 150)
        stats = cv2.connectedComponentsWithStats(mask.astype("uint8"))[2][1:]
        return [
            tuple(map(int, (x, y, w, h)))
            for x, y, w, h, area in stats
            if h >= max(22, image.height * 0.045)
            and 0.05 * h < w < 0.44 * h
            and area > 0.5 * w * h
        ]

    red, blue = bands(r, b), bands(b, r)
    bars = []
    for x, y, w, h in red:
        for bx, by, bw, bh in blue:
            if (
                abs(x + w / 2 - bx - bw / 2) < 0.6 * max(w, bw)
                and 0.72 < h / bh < 1.38
                and 0.6 < w / bw < 1.67
                and 0 <= by - y - h <= 0.65 * h
            ):
                bars.append((min(x, bx), y, max(x + w, bx + bw), by + bh))
    pairs = []
    for left in bars:
        for right in bars:
            height = left[3] - left[1]
            if (
                2.15 < (right[0] - left[0]) / height < 3.25
                and abs(left[1] - right[1]) < 0.14 * height
                and abs(left[3] - right[3]) < 0.14 * height
            ):
                pairs.append({"left_scale": left, "right_scale": right})
    return pairs[0] if len(pairs) == 1 else None
