"""The quick "is this a leaf photo?" check (app/leaf_check.py) and the 3-way verdict."""
import io

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app.disease_info import get_info
from app.leaf_check import check_leaf, measure
from app.model_service import PredictionResult
from app.preprocessing import ImageMeta

from .conftest import SAMPLES, SAMPLES_DIR, noise_image, spotted_leaf_image, text_page_image


def browser_resized(img: Image.Image) -> Image.Image:
    """What the web page uploads: max 512 px, JPEG quality 92."""
    img = img.convert("RGB")
    scale = min(1, 512 / max(img.size))
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return Image.open(io.BytesIO(buf.getvalue()))


def variants(img: Image.Image):
    w, h = img.size
    yield "original", img
    yield "browser-resized", browser_resized(img)
    yield "close-up crop", img.crop((int(w * .3), int(h * .3), int(w * .7), int(h * .7)))
    yield "darker", Image.eval(img.convert("RGB"), lambda v: int(v * .45))
    yield "blurred", img.convert("RGB").filter(ImageFilter.GaussianBlur(4))


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["file"] for s in SAMPLES])
def test_every_sample_leaf_photo_passes(sample):
    img = Image.open(SAMPLES_DIR / sample["file"])
    for name, variant in variants(img):
        result = check_leaf(variant)
        assert result.passed, f"{sample['file']} ({name}) rejected as {result.code}: {result.metrics}"


@pytest.mark.parametrize("color", [(60, 140, 50), (40, 80, 200), (255, 255, 255), (0, 0, 0), (120, 80, 40)],
                         ids=["green", "blue", "white", "black", "brown"])
def test_flat_colour_is_blank(color):
    assert check_leaf(Image.new("RGB", (300, 300), color)).code == "blank"


def test_smooth_gradient_is_blank():
    t = np.linspace(0, 1, 300)[None, :, None]
    arr = (np.array([40, 150, 40]) * (1 - t) + np.array([230, 220, 40]) * t).repeat(300, 0)
    assert check_leaf(Image.fromarray(arr.astype(np.uint8))).code == "blank"


@pytest.mark.parametrize("size", [(400, 400), (1000, 1000)])
def test_random_noise_is_rejected(size):
    assert check_leaf(noise_image(size)).code == "noise"


def test_checkerboard_pattern_is_rejected():
    board = ((np.indices((400, 400)) // 8).sum(0) % 2 * 255).astype(np.uint8)
    assert check_leaf(Image.fromarray(board).convert("RGB")).code == "noise"


def test_text_page_has_no_leaf_colours():
    assert check_leaf(text_page_image()).code == "no_leaf_colours"


def test_leaf_like_drawing_passes_to_the_model():
    assert check_leaf(spotted_leaf_image()).passed


def test_rejection_has_message_and_metrics():
    result = check_leaf(Image.new("RGB", (100, 100), (128, 128, 128)))
    assert not result.passed and result.message
    assert set(measure(Image.new("RGB", (10, 10))).keys()) == set(result.metrics.keys()) == {
        "colour_spread", "detail", "noise_ratio", "leaf_colour_share"}


# ---------------------------------------------------------------- 3-way verdict
def result_with(p_healthy, p_not_leaf=0.0):
    return PredictionResult(label="x", info=get_info("Tomato_healthy"), confidence=0.5, p_healthy=p_healthy,
                            p_not_leaf=p_not_leaf, top3=[], probabilities=None,
                            image=ImageMeta(1, 1, "JPEG"), inference_ms=0.0)


@pytest.mark.parametrize("p_healthy,p_not_leaf,verdict,confidence", [
    (0.80, 0.00, "healthy", 0.80),
    (0.50, 0.00, "healthy", 0.50),    # tie -> healthy (same rule as before: P(healthy) >= 0.5)
    (0.30, 0.00, "diseased", 0.70),
    (0.20, 0.50, "not_leaf", 0.50),
    (0.45, 0.40, "healthy", 0.45),    # P(diseased) = 0.15
    (0.10, 0.45, "diseased", 0.45),   # P(diseased) = 0.45 ties not_leaf -> leaf verdict wins
])
def test_three_way_verdict(p_healthy, p_not_leaf, verdict, confidence):
    r = result_with(p_healthy, p_not_leaf)
    assert r.verdict == verdict
    assert r.verdict_confidence == pytest.approx(confidence)


def test_not_a_leaf_class_info():
    for spelling in ("Not_a_leaf", "Background_without_leaves", "other"):
        info = get_info(spelling)
        assert info.is_leaf is False and info.is_healthy is False
        assert info.display_name == "Not a leaf / unsupported plant" and info.tips
    assert get_info("Tomato___healthy").is_leaf is True
