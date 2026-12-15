"""Turn uploaded image bytes into the exact tensor the model expects.

The trained model contains its own MobileNetV2 scaling (x / 127.5 - 1) and its
augmentation layers (inactive at prediction time), so the input here is simply
raw RGB pixels in the 0-255 range, resized to 224x224, as float32.

This module has no TensorFlow / LiteRT dependency so it can be shared by the
web app, the tests and the model-conversion script.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

IMG_SIZE = 224


class InvalidImageError(ValueError):
    """Raised when the uploaded bytes are not a readable image."""


@dataclass(frozen=True)
class ImageMeta:
    width: int
    height: int
    format: str | None


def load_rgb(data: bytes) -> tuple[Image.Image, ImageMeta]:
    """Decode bytes to an upright RGB image; transparent areas become white."""
    if not data:
        raise InvalidImageError("The file is empty.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("The file is not a valid image.") from exc

    meta = ImageMeta(width=img.width, height=img.height, format=img.format)
    img = ImageOps.exif_transpose(img)  # respect phone-camera rotation

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        img = background
    else:
        img = img.convert("RGB")
    return img, meta


def to_model_input(img: Image.Image) -> np.ndarray:
    """RGB image -> float32 array of shape (1, 224, 224, 3), values 0-255."""
    resized = img.resize((IMG_SIZE, IMG_SIZE), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32)
    return arr[np.newaxis, ...]


def preprocess(data: bytes) -> tuple[np.ndarray, ImageMeta]:
    """Bytes -> (model input tensor, original image metadata)."""
    img, meta = load_rgb(data)
    return to_model_input(img), meta
