"""FastAPI application: web API for leaf disease prediction.

Local:   uvicorn app.main:app --reload      (also serves the web page from public/)
Vercel:  detected automatically (app/main.py, variable `app`); public/ is served by the CDN.
"""
from __future__ import annotations

import datetime as dt
import logging
from functools import lru_cache

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .model_service import ModelService, PredictionResult
from .preprocessing import InvalidImageError
from .repository import MongoRepository, NullRepository, PredictionRepository
from .schemas import (ClassesResponse, ClassItem, FeedbackRequest, FeedbackResponse, HealthResponse,
                      HistoryResponse, PredictResponse, StatsResponse)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("plant-disease")

app = FastAPI(
    title="Plant Leaf Disease Detection API",
    version="1.0.0",
    description="Upload a leaf photo and get a Healthy / Diseased verdict, the most likely disease, "
                "confidence and care tips. Educational tool, not professional agricultural advice.",
)


# ---------------------------------------------------------------- dependencies
@lru_cache(maxsize=1)
def get_model_service() -> ModelService:
    log.info("Loading model from %s", config.MODEL_PATH)
    return ModelService(config.MODEL_PATH, config.CLASS_NAMES_PATH, config.MODEL_INFO_PATH)


@lru_cache(maxsize=1)
def get_repository() -> PredictionRepository:
    if not config.MONGODB_URI:
        log.info("MONGODB_URI not set: history and feedback are disabled")
        return NullRepository()
    try:
        return MongoRepository(config.MONGODB_URI, config.MONGODB_DB, config.MONGODB_COLLECTION)
    except Exception as exc:  # bad URI etc. -> keep the app usable
        log.error("Could not create MongoDB client: %s", exc)
        return NullRepository()


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error. Please try again."})


# ---------------------------------------------------------------- routes
@app.get("/", include_in_schema=False)
def index():
    page = config.PUBLIC_DIR / "index.html"
    return FileResponse(page) if page.is_file() else RedirectResponse("/index.html")


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health(model: ModelService = Depends(get_model_service),
           repo: PredictionRepository = Depends(get_repository)):
    return HealthResponse(status="ok", model_loaded=True, model_version=model.model_version,
                          num_classes=len(model.class_names), database=repo.status())


@app.get("/api/classes", response_model=ClassesResponse, tags=["model"])
def classes(model: ModelService = Depends(get_model_service)):
    items = [ClassItem(label=c, display_name=i.display_name, crop=i.crop, is_healthy=i.is_healthy)
             for c, i in zip(model.class_names, model.infos)]
    return ClassesResponse(classes=items, crops=model.crops)


@app.post("/api/predict", response_model=PredictResponse, tags=["model"])
def predict(file: UploadFile = File(..., description="Leaf photo (JPG, PNG, WEBP or BMP, max 4 MB)"),
            model: ModelService = Depends(get_model_service),
            repo: PredictionRepository = Depends(get_repository)):
    if file.content_type and file.content_type not in config.ALLOWED_CONTENT_TYPES:
        raise HTTPException(400, "Unsupported file type. Please upload a JPG, PNG, WEBP or BMP image.")
    data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"Image is too large. Maximum size is {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    try:
        result = model.predict(data)
    except InvalidImageError as exc:
        raise HTTPException(400, str(exc)) from exc
    if result.image.format and result.image.format not in config.ALLOWED_IMAGE_FORMATS:
        raise HTTPException(400, "Unsupported image format. Please upload a JPG, PNG, WEBP or BMP image.")

    low_conf = result.confidence < config.LOW_CONFIDENCE
    record = _record(result, low_conf, model.model_version, len(data), file.content_type)
    prediction_id, saved = None, False
    if repo.enabled:
        try:
            prediction_id = repo.save(record)
            saved = prediction_id is not None
        except Exception as exc:  # database problems must never break predictions
            log.warning("Could not save prediction: %s", exc)

    info = result.info
    return {
        "id": prediction_id,
        "saved": saved,
        "verdict": {"status": result.verdict, "confidence": round(result.verdict_confidence, 4)},
        "prediction": {"label": result.label, "display_name": info.display_name, "crop": info.crop,
                       "disease": info.disease, "is_healthy": info.is_healthy,
                       "confidence": round(result.confidence, 4)},
        "top3": [{"label": c.label, "display_name": c.display_name, "confidence": round(c.confidence, 4)}
                 for c in result.top3],
        "low_confidence": low_conf,
        "info": {"cause": info.cause, "description": info.description, "tips": info.tips},
        "inference_ms": result.inference_ms,
        "model_version": model.model_version,
    }


@app.get("/api/history", response_model=HistoryResponse, tags=["history"])
def history(limit: int = Query(10, ge=1, le=50), repo: PredictionRepository = Depends(get_repository)):
    if not repo.enabled:
        return {"enabled": False, "items": []}
    try:
        return {"enabled": True, "items": repo.recent(limit)}
    except Exception as exc:
        log.warning("History query failed: %s", exc)
        raise HTTPException(503, "History is temporarily unavailable.") from exc


@app.post("/api/predictions/{prediction_id}/feedback", response_model=FeedbackResponse, tags=["history"])
def feedback(prediction_id: str, body: FeedbackRequest,
             model: ModelService = Depends(get_model_service),
             repo: PredictionRepository = Depends(get_repository)):
    if not repo.enabled:
        raise HTTPException(503, "Feedback is unavailable because no database is configured.")
    if body.actual_label is not None and body.actual_label not in model.class_names:
        raise HTTPException(422, "actual_label must be one of the model's class labels.")
    try:
        found = repo.add_feedback(prediction_id, body.correct, body.actual_label)
    except Exception as exc:
        log.warning("Feedback update failed: %s", exc)
        raise HTTPException(503, "Feedback could not be saved right now.") from exc
    if not found:
        raise HTTPException(404, "Prediction not found.")
    return {"ok": True}


@app.get("/api/stats", response_model=StatsResponse, tags=["history"])
def stats(repo: PredictionRepository = Depends(get_repository)):
    if not repo.enabled:
        return {"enabled": False, **NullRepository().stats()}
    try:
        return {"enabled": True, **repo.stats()}
    except Exception as exc:
        log.warning("Stats query failed: %s", exc)
        raise HTTPException(503, "Statistics are temporarily unavailable.") from exc


def _record(result: PredictionResult, low_conf: bool, model_version: str, size: int, ctype: str | None) -> dict:
    info = result.info
    return {
        "created_at": dt.datetime.now(dt.timezone.utc),
        "verdict": result.verdict,
        "verdict_confidence": round(result.verdict_confidence, 4),
        "p_diseased": round(1.0 - result.p_healthy, 4),
        "label": result.label,
        "display_name": info.display_name,
        "crop": info.crop,
        "confidence": round(result.confidence, 4),
        "top3": [{"label": c.label, "confidence": round(c.confidence, 4)} for c in result.top3],
        "low_confidence": low_conf,
        "inference_ms": result.inference_ms,
        "model_version": model_version,
        "image": {"width": result.image.width, "height": result.image.height, "bytes": size, "type": ctype},
        "feedback": None,
    }


# Local development only: serve the web page's static files. On Vercel, public/ is served by the CDN.
if not config.ON_VERCEL and config.PUBLIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=config.PUBLIC_DIR, html=True), name="public")
