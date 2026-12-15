"""Application settings (paths, limits, environment variables)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader for local runs (KEY=VALUE lines). Never overrides real env vars."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


ON_VERCEL = bool(os.getenv("VERCEL"))
if not ON_VERCEL:
    _load_dotenv(ROOT / ".env")

# Model bundle (swap these files to upgrade the model; no code changes needed)
MODEL_DIR = Path(os.getenv("MODEL_DIR", ROOT / "model"))
MODEL_PATH = MODEL_DIR / "plant_disease.tflite"
CLASS_NAMES_PATH = MODEL_DIR / "class_names.json"
MODEL_INFO_PATH = MODEL_DIR / "model_info.json"

PUBLIC_DIR = ROOT / "public"

# Uploads (Vercel rejects request bodies over 4.5 MB, so stay below it)
MAX_UPLOAD_BYTES = 4 * 1024 * 1024
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/bmp"}
ALLOWED_IMAGE_FORMATS = {"JPEG", "MPO", "PNG", "WEBP", "BMP"}

# Below this top-class confidence the page shows "Not sure / plant may not be supported"
LOW_CONFIDENCE = float(os.getenv("LOW_CONFIDENCE", "0.70"))
# Quick "is this a leaf photo?" check before the model (app/leaf_check.py). Set LEAF_CHECK=0 to turn it off.
LEAF_CHECK = os.getenv("LEAF_CHECK", "1").strip().lower() not in ("0", "false", "no", "off")

# MongoDB Atlas (optional: without MONGODB_URI the app runs and history is disabled)
MONGODB_URI = os.getenv("MONGODB_URI", "").strip() or None
MONGODB_DB = os.getenv("MONGODB_DB", "plant_disease").strip() or "plant_disease"
MONGODB_COLLECTION = "predictions"

# Amazon DynamoDB (alternative to MongoDB; used when DYNAMODB_TABLE is set and MONGODB_URI is not)
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "").strip() or None
# Own variable on purpose: Vercel sets AWS_REGION itself to wherever the function runs.
DYNAMODB_REGION = os.getenv("DYNAMODB_REGION", "").strip() or "ap-southeast-2"
# IAM role that Vercel's OIDC token may assume (keyless access). Empty = normal boto3 credentials (local use).
AWS_ROLE_ARN = os.getenv("AWS_ROLE_ARN", "").strip() or None
