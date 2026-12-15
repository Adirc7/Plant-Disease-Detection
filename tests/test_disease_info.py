import json

import pytest

from app.disease_info import get_info, is_known, normalize

from .conftest import ROOT

CURRENT_LABELS = json.loads((ROOT / "model" / "class_names.json").read_text(encoding="utf-8"))

# Folder names of the full 38-class PlantVillage dataset (planned model upgrade)
PLANTVILLAGE_38 = [
    "Apple___Apple_scab", "Apple___Black_rot", "Apple___Cedar_apple_rust", "Apple___healthy",
    "Blueberry___healthy", "Cherry_(including_sour)___Powdery_mildew", "Cherry_(including_sour)___healthy",
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot", "Corn_(maize)___Common_rust_",
    "Corn_(maize)___Northern_Leaf_Blight", "Corn_(maize)___healthy", "Grape___Black_rot",
    "Grape___Esca_(Black_Measles)", "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)", "Grape___healthy",
    "Orange___Haunglongbing_(Citrus_greening)", "Peach___Bacterial_spot", "Peach___healthy",
    "Pepper,_bell___Bacterial_spot", "Pepper,_bell___healthy", "Potato___Early_blight", "Potato___Late_blight",
    "Potato___healthy", "Raspberry___healthy", "Soybean___healthy", "Squash___Powdery_mildew",
    "Strawberry___Leaf_scorch", "Strawberry___healthy", "Tomato___Bacterial_spot", "Tomato___Early_blight",
    "Tomato___Late_blight", "Tomato___Leaf_Mold", "Tomato___Septoria_leaf_spot",
    "Tomato___Spider_mites Two-spotted_spider_mite", "Tomato___Target_Spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus", "Tomato___Tomato_mosaic_virus", "Tomato___healthy",
]


@pytest.mark.parametrize("label", CURRENT_LABELS + PLANTVILLAGE_38)
def test_every_label_has_info(label):
    assert is_known(label), f"no disease info for {label}"
    info = get_info(label)
    assert info.crop and info.disease and info.description
    assert info.is_healthy == ("healthy" in label.lower())
    if not info.is_healthy:
        assert info.cause and len(info.tips) >= 2


def test_different_spellings_resolve_to_same_entry():
    assert get_info("Tomato__Tomato_YellowLeaf__Curl_Virus") is get_info("Tomato___Tomato_Yellow_Leaf_Curl_Virus")
    assert get_info("Pepper__bell___healthy") is get_info("Pepper,_bell___healthy")
    assert normalize("Tomato_Spider_mites_Two_spotted_spider_mite") == normalize(
        "Tomato___Spider_mites Two-spotted_spider_mite")


def test_unknown_label_gets_a_readable_fallback():
    info = get_info("Mango___Anthracnose")
    assert not is_known("Mango___Anthracnose")
    assert info.crop == "Mango" and info.disease == "Anthracnose" and not info.is_healthy
    assert get_info("Mango___healthy").is_healthy
