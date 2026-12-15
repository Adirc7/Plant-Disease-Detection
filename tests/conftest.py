import io
import json
import pathlib

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.disease_info import normalize
from app.repository import InMemoryRepository

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLES_DIR = ROOT / "public" / "samples"
SAMPLES = json.loads((SAMPLES_DIR / "samples.json").read_text(encoding="utf-8"))
# Tests read the class list from the model bundle, so they keep passing after a model upgrade (15 -> 38 classes).
CLASS_NAMES = json.loads((ROOT / "model" / "class_names.json").read_text(encoding="utf-8"))
NUM_HEALTHY = sum("healthy" in c.lower() for c in CLASS_NAMES)


def same_label(a: str, b: str) -> bool:
    """True if two labels name the same class (ignores spelling differences between dataset versions)."""
    return normalize(a) == normalize(b)


def model_label(spelling: str) -> str:
    """The model's own spelling of a class, e.g. 'Tomato_Late_blight' or 'Tomato___Late_blight'."""
    return next(c for c in CLASS_NAMES if same_label(c, spelling))


def sample_bytes(label_part: str) -> bytes:
    """Bytes of the sample photo whose file name contains `label_part`, e.g. 'tomato-healthy'."""
    match = next(s for s in SAMPLES if label_part in s["file"])
    return (SAMPLES_DIR / match["file"]).read_bytes()


def jpeg_bytes(size=(300, 200), color=(70, 140, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


def transparent_png_bytes(size=(120, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, (0, 0, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


def to_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def noise_image(size=(400, 400), seed=0) -> Image.Image:
    """Random coloured noise - clearly not a photo."""
    return Image.fromarray(np.random.default_rng(seed).integers(0, 256, (*size, 3), dtype=np.uint8))


def text_page_image() -> Image.Image:
    """A white page with black text: has detail, but no leaf colours."""
    img = Image.new("RGB", (400, 400), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    for y in range(20, 380, 18):
        draw.text((20, y), "The quick brown fox jumps over the lazy dog 0123", fill=(0, 0, 0))
    return img


def spotted_leaf_image() -> Image.Image:
    """Green surface with brown spots and a light photo-like texture: passes the leaf-photo check."""
    rng = np.random.default_rng(0)
    img = Image.new("RGB", (400, 400), (60, 140, 50))
    draw = ImageDraw.Draw(img)
    for _ in range(25):
        x, y = rng.integers(20, 380, 2)
        r = int(rng.integers(5, 18))
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(110, 70, 30))
    texture = rng.normal(0, 8, (400, 400, 1))  # real photos are never perfectly flat
    return Image.fromarray(np.clip(np.asarray(img, dtype=np.float64) + texture, 0, 255).astype(np.uint8))


@pytest.fixture(scope="session")
def model_service():
    from app.main import get_model_service
    return get_model_service()


@pytest.fixture
def repo():
    return InMemoryRepository()


@pytest.fixture
def client(repo):
    from app.main import app, get_repository
    app.dependency_overrides[get_repository] = lambda: repo
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def upload(client, data: bytes, name="leaf.jpg", ctype="image/jpeg"):
    return client.post("/api/predict", files={"file": (name, data, ctype)})
