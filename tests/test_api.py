import pytest
from fastapi.testclient import TestClient

from app import config
from app.repository import NullRepository

from .conftest import (CLASS_NAMES, NUM_HEALTHY, jpeg_bytes, model_label, noise_image, sample_bytes,
                       spotted_leaf_image, text_page_image, to_jpeg, transparent_png_bytes, upload)


# ---------------------------------------------------------------- system & page
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["model_loaded"] is True
    assert body["num_classes"] == len(CLASS_NAMES) and body["database"] == "connected"


def test_classes(client):
    body = client.get("/api/classes").json()
    assert [c["label"] for c in body["classes"]] == CLASS_NAMES
    assert {"Pepper (bell)", "Potato", "Tomato"} <= set(body["crops"])
    assert sum(c["is_healthy"] for c in body["classes"]) == NUM_HEALTHY


def test_web_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Leaf Disease Check" in r.text


# ---------------------------------------------------------------- predict
def test_predict_diseased_sample(client, repo):
    r = upload(client, sample_bytes("potato-late-blight"))
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"]["status"] == "diseased"
    assert body["prediction"]["label"] == model_label("Potato___Late_blight")
    assert body["prediction"]["crop"] == "Potato"
    assert body["info"]["tips"]
    assert body["saved"] is True and body["id"]
    confs = [c["confidence"] for c in body["top3"]]
    assert confs == sorted(confs, reverse=True)
    # stored record has metadata only - never the image itself
    (record,) = repo.records
    assert record["label"] == model_label("Potato___Late_blight")
    assert set(record["image"]) == {"width", "height", "bytes", "type"}


def test_predict_healthy_sample(client):
    body = upload(client, sample_bytes("pepper-bell-healthy")).json()
    assert body["verdict"]["status"] == "healthy"
    assert body["prediction"]["is_healthy"] is True


def test_low_confidence_flag_matches_threshold(client):
    body = upload(client, to_jpeg(spotted_leaf_image())).json()  # leaf-like drawing the model is unsure about
    assert body["verdict"]["status"] in ("healthy", "diseased")
    assert body["low_confidence"] == (body["prediction"]["confidence"] < config.LOW_CONFIDENCE)


def test_transparent_png_is_accepted(client):
    r = upload(client, transparent_png_bytes(), "leaf.png", "image/png")
    assert r.status_code == 200
    assert r.json()["not_leaf"]["code"] == "blank"  # fully transparent -> plain white -> not a leaf photo


# ---------------------------------------------------------------- "not a leaf" answers
@pytest.mark.parametrize("image_bytes,code", [
    (jpeg_bytes(color=(128, 128, 128)), "blank"),         # plain grey square
    (jpeg_bytes(color=(60, 140, 50)), "blank"),           # plain green square (model said "Late blight 100 %")
    (to_jpeg(noise_image()), "noise"),                    # random noise (model said "Healthy 99.7 %")
    (to_jpeg(text_page_image()), "no_leaf_colours"),      # a page of text
], ids=["grey", "green", "noise", "text"])
def test_not_a_leaf_photo_gets_not_leaf_answer(client, repo, image_bytes, code):
    r = upload(client, image_bytes)
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == {"status": "not_leaf", "confidence": None}
    assert body["not_leaf"]["code"] == code and body["not_leaf"]["message"]
    assert body["prediction"] is None and body["top3"] == [] and body["info"] is None
    assert body["saved"] is False and body["id"] is None
    assert repo.records == []  # not-a-leaf images are not stored


def test_leaf_check_can_be_turned_off(client, monkeypatch):
    monkeypatch.setattr(config, "LEAF_CHECK", False)
    body = upload(client, jpeg_bytes(color=(128, 128, 128))).json()
    assert body["verdict"]["status"] in ("healthy", "diseased")
    assert body["not_leaf"] is None


def test_model_not_a_leaf_class_gives_not_leaf_answer(client, repo, model_service, monkeypatch):
    """A retrained model with a "Not_a_leaf" class can reject images the quick check lets through."""
    from app.disease_info import get_info
    from app.model_service import ClassProbability, PredictionResult

    def fake_predict_image(img, meta):
        return PredictionResult(
            label="Not_a_leaf", info=get_info("Not_a_leaf"), confidence=0.9, p_healthy=0.06, p_not_leaf=0.9,
            top3=[ClassProbability("Not_a_leaf", "Not a leaf / unsupported plant", 0.9)],
            probabilities=None, image=meta, inference_ms=1.0)

    monkeypatch.setattr(model_service, "predict_image", fake_predict_image)
    body = upload(client, sample_bytes("tomato-healthy")).json()
    assert body["verdict"] == {"status": "not_leaf", "confidence": 0.9}
    assert body["not_leaf"]["code"] == "model"
    assert body["prediction"]["label"] == "Not_a_leaf" and body["info"]["tips"]
    assert body["saved"] is False and repo.records == []


@pytest.mark.parametrize("data,name,ctype,status", [
    (b"hello", "notes.txt", "text/plain", 400),            # wrong type
    (b"", "empty.jpg", "image/jpeg", 400),                 # empty file
    (b"not really a jpeg", "fake.jpg", "image/jpeg", 400),  # corrupt image
    (b"\xff" * (config.MAX_UPLOAD_BYTES + 1), "huge.jpg", "image/jpeg", 413),  # too large
])
def test_predict_rejects_bad_uploads(client, repo, data, name, ctype, status):
    r = upload(client, data, name, ctype)
    assert r.status_code == status
    assert isinstance(r.json()["detail"], str)
    assert repo.records == []


def test_predict_without_file_is_422(client):
    assert client.post("/api/predict").status_code == 422


# ---------------------------------------------------------------- history, feedback, stats
def test_history_newest_first(client):
    first = upload(client, sample_bytes("tomato-healthy")).json()["id"]
    second = upload(client, sample_bytes("tomato-leaf-mold")).json()["id"]
    body = client.get("/api/history?limit=10").json()
    assert body["enabled"] is True
    assert [i["id"] for i in body["items"]] == [second, first]


def test_feedback_flow(client, repo):
    pid = upload(client, sample_bytes("tomato-early-blight")).json()["id"]
    r = client.post(f"/api/predictions/{pid}/feedback", json={"correct": False, "actual_label": model_label("Tomato_Late_blight")})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert repo.records[0]["feedback"]["actual_label"] == model_label("Tomato_Late_blight")


def test_feedback_unknown_id_is_404(client):
    assert client.post("/api/predictions/does-not-exist/feedback", json={"correct": True}).status_code == 404


def test_feedback_rejects_unknown_label(client):
    pid = upload(client, sample_bytes("tomato-healthy")).json()["id"]
    r = client.post(f"/api/predictions/{pid}/feedback", json={"correct": False, "actual_label": "Banana___rot"})
    assert r.status_code == 422


def test_stats(client):
    pid = upload(client, sample_bytes("tomato-healthy")).json()["id"]
    upload(client, sample_bytes("potato-early-blight"))
    upload(client, sample_bytes("tomato-target-spot"))
    client.post(f"/api/predictions/{pid}/feedback", json={"correct": True})
    s = client.get("/api/stats").json()
    assert (s["enabled"], s["total"], s["healthy"], s["diseased"]) == (True, 3, 1, 2)
    assert s["feedback"] == {"total": 1, "correct": 1, "accuracy": 1.0}


# ---------------------------------------------------------------- database unavailable / not configured
class FailingRepository:
    enabled = True

    def save(self, record):
        raise ConnectionError("database down")

    def status(self):
        return "error"


def _client_with(repo):
    from app.main import app, get_repository
    app.dependency_overrides[get_repository] = lambda: repo
    return app, TestClient(app)


def test_prediction_still_works_when_database_is_down():
    app, c = _client_with(FailingRepository())
    try:
        r = upload(c, sample_bytes("tomato-healthy"))
        assert r.status_code == 200
        assert r.json()["saved"] is False and r.json()["id"] is None
    finally:
        app.dependency_overrides.clear()


def test_without_database_history_is_disabled():
    app, c = _client_with(NullRepository())
    try:
        assert upload(c, sample_bytes("tomato-healthy")).json()["saved"] is False
        assert c.get("/api/history").json() == {"enabled": False, "items": []}
        assert c.get("/api/stats").json()["enabled"] is False
        assert c.post("/api/predictions/x/feedback", json={"correct": True}).status_code == 503
        assert c.get("/api/health").json()["database"] == "disabled"
    finally:
        app.dependency_overrides.clear()
