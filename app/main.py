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

from . import aws_auth, config
from .leaf_check import check_leaf
from .model_service import ModelService, PredictionResult
from .preprocessing import InvalidImageError, load_rgb
from .repository import DynamoRepository, MongoRepository, NullRepository, PredictionRepository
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
    """Pick the database from environment variables: MongoDB, else DynamoDB, else none."""
    try:
        if config.MONGODB_URI:
            return MongoRepository(config.MONGODB_URI, config.MONGODB_DB, config.MONGODB_COLLECTION)
        if config.DYNAMODB_TABLE:
            session = aws_auth.make_session(config.DYNAMODB_REGION, config.AWS_ROLE_ARN)
            log.info("Using DynamoDB table %s in %s (%s credentials)", config.DYNAMODB_TABLE,
                     config.DYNAMODB_REGION, "Vercel OIDC role" if config.AWS_ROLE_ARN else "default AWS")
            return DynamoRepository(config.DYNAMODB_TABLE, config.DYNAMODB_REGION, session=session)
    except Exception as exc:  # bad settings -> keep the app usable without history
        log.error("Could not set up the database: %s", exc)
        return NullRepository()
    log.info("No database configured (MONGODB_URI / DYNAMODB_TABLE): history and feedback are disabled")
    return NullRepository()


@app.middleware("http")
async def capture_vercel_oidc_token(request: Request, call_next):
    """Vercel sends a short-lived OIDC token with each request; DynamoDB access exchanges it for AWS credentials."""
    aws_auth.remember_token(request.headers.get("x-vercel-oidc-token"))
    return await call_next(request)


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
                          num_classes=len(model.class_names), database=repo.status(),
                          database_backend=getattr(repo, "backend", "none"))


@app.get("/api/classes", response_model=ClassesResponse, tags=["model"])
def classes(model: ModelService = Depends(get_model_service)):
    items = [ClassItem(label=c, display_name=i.display_name, crop=i.crop, is_healthy=i.is_healthy, is_leaf=i.is_leaf)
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
        img, meta = load_rgb(data)
    except InvalidImageError as exc:
        raise HTTPException(400, str(exc)) from exc
    if meta.format and meta.format not in config.ALLOWED_IMAGE_FORMATS:
        raise HTTPException(400, "Unsupported image format. Please upload a JPG, PNG, WEBP or BMP image.")

    # Step 1: quick "is this a leaf photo?" check (blank image, noise, no leaf colours) - see app/leaf_check.py
    if config.LEAF_CHECK:
        check = check_leaf(img)
        if not check.passed:
            log.info("Not a leaf photo (%s): %s", check.code, {k: round(v, 3) for k, v in check.metrics.items()})
            return _not_leaf_response(check.code, check.message, model.model_version)

    # Step 2: the model. A model trained with a "not a leaf" class can also reject the image here.
    result = model.predict_image(img, meta)
    if result.verdict == "not_leaf":
        return _not_leaf_response("model", MODEL_NOT_LEAF_MESSAGE, model.model_version, result)

    low_conf = result.confidence < config.LOW_CONFIDENCE
    record = _record(result, low_conf, model.model_version, len(data), file.content_type)
    prediction_id, saved = None, False
    if repo.enabled:
        try:
            prediction_id = repo.save(record)
            saved = prediction_id is not None
        except Exception as exc:  # database problems must never break predictions
            log.warning("Could not save prediction: %s", exc)

    return {
        "id": prediction_id,
        "saved": saved,
        "verdict": {"status": result.verdict, "confidence": round(result.verdict_confidence, 4)},
        "prediction": _prediction(result),
        "top3": _top3(result),
        "low_confidence": low_conf,
        "info": _info(result),
        "not_leaf": None,
        "inference_ms": result.inference_ms,
        "model_version": model.model_version,
    }


MODEL_NOT_LEAF_MESSAGE = "The model thinks this is not a leaf of a plant it knows."


def _prediction(result: PredictionResult) -> dict:
    info = result.info
    return {"label": result.label, "display_name": info.display_name, "crop": info.crop,
            "disease": info.disease, "is_healthy": info.is_healthy, "confidence": round(result.confidence, 4)}


def _top3(result: PredictionResult) -> list[dict]:
    return [{"label": c.label, "display_name": c.display_name, "confidence": round(c.confidence, 4)}
            for c in result.top3]


def _info(result: PredictionResult) -> dict:
    return {"cause": result.info.cause, "description": result.info.description, "tips": result.info.tips}


def _not_leaf_response(code: str, message: str, model_version: str, result: PredictionResult | None = None) -> dict:
    """Answer for images that are not a leaf photo. These are not saved to the database."""
    return {
        "id": None,
        "saved": False,
        "verdict": {"status": "not_leaf",
                    "confidence": round(result.verdict_confidence, 4) if result else None},
        "prediction": _prediction(result) if result else None,
        "top3": _top3(result) if result else [],
        "low_confidence": False,
        "info": _info(result) if result else None,
        "not_leaf": {"code": code, "message": message},
        "inference_ms": result.inference_ms if result else 0.0,
        "model_version": model_version,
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
