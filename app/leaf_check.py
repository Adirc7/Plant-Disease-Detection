"""Quick "is this a leaf photo?" check, run before the model.

Why: the classifier always answers with one of the classes it was trained on, even for a
blank image or random noise, and often with high confidence (a plain green square came out
as "Tomato - Late blight 100 %"). This check rejects images that clearly cannot be a leaf
photo, using three simple statistics of a 128x128 copy of the image:

1. blank       - almost one flat colour (colour spread < 6) or no detail at all
                 (average difference between neighbouring pixels < 0.7)
2. noise       - neighbouring pixels differ almost as much as the whole image does
                 (ratio > 0.85). Real photos are smooth locally (<= 0.69 on every test
                 leaf photo); random noise is ~0.95, an 8 px checkerboard 0.89.
3. no colours  - fewer than 5 % of pixels have leaf colours: green, yellow or brown
                 (hue 15-170 deg, saturation >= 0.20, brightness >= 0.15). Leaf photos had
                 at least 12 %, even darkened; documents, blue/grey images had ~0 %.

Thresholds were calibrated on the 15 sample photos and 2 user photos, each also browser-
resized, cropped to a close-up, darkened and blurred (all 85 pass), and on flat colours,
gradients, noise, a checkerboard, a text page and Windows wallpapers.

The check is deliberately cautious: it only stops obvious non-leaves. Everything else goes
to the model, whose "Not sure" warning (and, after retraining, its "Not a leaf" class)
handles harder cases such as photos of unsupported plants.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

CHECK_SIZE = 128
MIN_COLOUR_SPREAD = 6.0       # max per-channel standard deviation (0-255 scale)
MIN_DETAIL = 0.7              # mean absolute neighbour difference of the grey image
MAX_NOISE_RATIO = 0.85        # neighbour difference / grey standard deviation
MIN_LEAF_COLOUR_SHARE = 0.05  # share of pixels with leaf colours

MESSAGES = {
    "blank": "This image is blank or has almost no detail (one flat colour, a smooth gradient, or very blurry).",
    "noise": "This image looks like random noise or a repeating pattern, not a photo.",
    "no_leaf_colours": "No green, yellow or brown leaf colours were found in this image.",
}


@dataclass(frozen=True)
class LeafCheck:
    passed: bool
    code: str | None = None          # "blank", "noise" or "no_leaf_colours" when rejected
    message: str | None = None
    metrics: dict[str, float] = field(default_factory=dict)


def measure(img: Image.Image) -> dict[str, float]:
    """Image statistics used by the check (also handy for calibrating the thresholds)."""
    small = img.convert("RGB").resize((CHECK_SIZE, CHECK_SIZE), Image.Resampling.BILINEAR)
    rgb = np.asarray(small, dtype=np.float32)
    grey = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    detail = (np.abs(np.diff(grey, axis=1)).mean() + np.abs(np.diff(grey, axis=0)).mean()) / 2

    hsv = np.asarray(small.convert("HSV"), dtype=np.float32) / 255.0
    hue_deg, sat, val = hsv[..., 0] * 360.0, hsv[..., 1], hsv[..., 2]
    leaf_colour = (hue_deg >= 15) & (hue_deg <= 170) & (sat >= 0.20) & (val >= 0.15)

    grey_std = float(grey.std())
    return {
        "colour_spread": float(rgb.std(axis=(0, 1)).max()),
        "detail": float(detail),
        "noise_ratio": float(detail / grey_std) if grey_std > 1e-6 else 0.0,
        "leaf_colour_share": float(leaf_colour.mean()),
    }


def check_leaf(img: Image.Image) -> LeafCheck:
    m = measure(img)
    if m["colour_spread"] < MIN_COLOUR_SPREAD or m["detail"] < MIN_DETAIL:
        code = "blank"
    elif m["noise_ratio"] > MAX_NOISE_RATIO:
        code = "noise"
    elif m["leaf_colour_share"] < MIN_LEAF_COLOUR_SHARE:
        code = "no_leaf_colours"
    else:
        return LeafCheck(passed=True, metrics=m)
    return LeafCheck(passed=False, code=code, message=MESSAGES[code], metrics=m)
