"""Request/response models (they also generate the API docs at /docs)."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class Verdict(BaseModel):
    status: Literal["healthy", "diseased", "not_leaf"]
    confidence: float | None = Field(
        description="Probability of the verdict (0-1); null when the leaf-photo check rejected the image")


class NotLeaf(BaseModel):
    code: Literal["blank", "noise", "no_leaf_colours", "model"] = Field(
        description="Which check decided: the quick image check (blank/noise/no_leaf_colours) or the model's "
                    "'not a leaf' class (model)")
    message: str


class ClassProb(BaseModel):
    label: str
    display_name: str
    confidence: float


class Prediction(BaseModel):
    label: str
    display_name: str
    crop: str
    disease: str
    is_healthy: bool
    confidence: float


class Info(BaseModel):
    cause: str
    description: str
    tips: list[str]


class PredictResponse(BaseModel):
    id: str | None = Field(description="Database id of this prediction (null if not saved)")
    saved: bool
    verdict: Verdict
    prediction: Prediction | None = Field(description="Most likely class (null when the image is not a leaf photo)")
    top3: list[ClassProb]
    low_confidence: bool
    info: Info | None
    not_leaf: NotLeaf | None = Field(default=None, description="Set when verdict.status is 'not_leaf'")
    inference_ms: float
    model_version: str


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    model_version: str
    num_classes: int
    database: Literal["connected", "disabled", "error"]
    database_backend: str = Field(default="none", description="mongodb, dynamodb or none")


class ClassItem(BaseModel):
    label: str
    display_name: str
    crop: str
    is_healthy: bool
    is_leaf: bool = True


class ClassesResponse(BaseModel):
    classes: list[ClassItem]
    crops: list[str]


class FeedbackRequest(BaseModel):
    correct: bool
    actual_label: str | None = Field(default=None, description="Correct class label, if the user knows it")


class FeedbackResponse(BaseModel):
    ok: bool


class HistoryItem(BaseModel):
    id: str
    created_at: dt.datetime
    verdict: str
    verdict_confidence: float | None = None
    label: str
    display_name: str
    crop: str
    confidence: float
    low_confidence: bool
    feedback: dict | None = None


class HistoryResponse(BaseModel):
    enabled: bool
    items: list[HistoryItem]


class LabelCount(BaseModel):
    label: str
    count: int


class FeedbackStats(BaseModel):
    total: int
    correct: int
    accuracy: float | None


class StatsResponse(BaseModel):
    enabled: bool
    total: int
    healthy: int
    diseased: int
    top_labels: list[LabelCount]
    feedback: FeedbackStats
