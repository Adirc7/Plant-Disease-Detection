import io

import numpy as np
import pytest
from PIL import Image

from app.preprocessing import InvalidImageError, load_rgb, preprocess

from .conftest import (CLASS_NAMES, SAMPLES, SAMPLES_DIR, jpeg_bytes, same_label, sample_bytes,
                       transparent_png_bytes)


# ---------------------------------------------------------------- preprocessing
def test_preprocess_shape_dtype_and_range():
    x, meta = preprocess(jpeg_bytes(size=(640, 480)))
    assert x.shape == (1, 224, 224, 3)
    assert x.dtype == np.float32
    assert 0.0 <= x.min() and x.max() <= 255.0
    assert (meta.width, meta.height) == (640, 480)


def test_transparent_png_is_flattened_onto_white():
    x, _ = preprocess(transparent_png_bytes())
    assert np.all(x == 255.0)


def test_exif_rotation_is_applied():
    img = Image.new("RGB", (300, 200), (10, 120, 10))
    exif = img.getexif()
    exif[0x0112] = 6  # "rotate 90 degrees" as written by phone cameras
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    rgb, _ = load_rgb(buf.getvalue())
    assert rgb.size == (200, 300)


@pytest.mark.parametrize("data", [b"", b"this is not an image", b"\xff\xd8\xff\xe0broken jpeg"])
def test_invalid_input_raises(data):
    with pytest.raises(InvalidImageError):
        preprocess(data)


# ---------------------------------------------------------------- prediction
@pytest.mark.parametrize("sample", SAMPLES, ids=[s["file"] for s in SAMPLES])
def test_each_sample_is_classified_correctly(model_service, sample):
    result = model_service.predict((SAMPLES_DIR / sample["file"]).read_bytes())
    assert same_label(result.label, sample["label"]), f"{sample['file']}: got {result.label}"


def test_probabilities_are_valid_and_top3_sorted(model_service):
    result = model_service.predict(sample_bytes("potato-early-blight"))
    assert result.probabilities.sum() == pytest.approx(1.0, abs=1e-3)
    assert np.all((result.probabilities >= 0) & (result.probabilities <= 1))
    confs = [c.confidence for c in result.top3]
    assert len(confs) == 3 and confs == sorted(confs, reverse=True)
    assert result.top3[0].label == result.label


def test_verdict_healthy_vs_diseased(model_service):
    healthy = model_service.predict(sample_bytes("tomato-healthy"))
    diseased = model_service.predict(sample_bytes("tomato-late-blight"))
    assert healthy.verdict == "healthy"
    assert diseased.verdict == "diseased"
    for r in (healthy, diseased):
        assert 0.0 <= r.p_healthy <= 1.0
        assert 0.5 <= r.verdict_confidence <= 1.0


def test_model_and_class_list_agree(model_service):
    assert model_service.class_names == CLASS_NAMES
    assert len(model_service.infos) == len(CLASS_NAMES)
    assert {"Pepper (bell)", "Potato", "Tomato"} <= set(model_service.crops)
