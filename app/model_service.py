"""Loads the TensorFlow Lite model once and turns image bytes into a prediction."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from .disease_info import DiseaseInfo, get_info
from .preprocessing import ImageMeta, load_rgb, to_model_input


@dataclass(frozen=True)
class ClassProbability:
    label: str
    display_name: str
    confidence: float


@dataclass(frozen=True)
class PredictionResult:
    label: str
    info: DiseaseInfo
    confidence: float          # probability of the top class
    p_healthy: float           # sum of probabilities of all "healthy" classes
    p_not_leaf: float          # sum of probabilities of "not a leaf" classes (0 if the model has none)
    top3: list[ClassProbability]
    probabilities: np.ndarray
    image: ImageMeta
    inference_ms: float

    @property
    def p_diseased(self) -> float:
        return max(0.0, 1.0 - self.p_healthy - self.p_not_leaf)

    @property
    def verdict(self) -> str:
        """The largest of P(healthy), P(diseased) and P(not a leaf).

        With no "not a leaf" class this is simply: healthy if P(healthy) >= 0.5."""
        if self.p_not_leaf > max(self.p_healthy, self.p_diseased):
            return "not_leaf"
        return "healthy" if self.p_healthy >= self.p_diseased else "diseased"

    @property
    def verdict_confidence(self) -> float:
        return {"healthy": self.p_healthy, "diseased": self.p_diseased, "not_leaf": self.p_not_leaf}[self.verdict]


class ModelService:
    """Wraps a LiteRT (TensorFlow Lite) interpreter. Thread-safe via a lock."""

    def __init__(self, model_path: Path, class_names_path: Path, info_path: Path | None = None):
        from ai_edge_litert.interpreter import Interpreter  # imported lazily: heavy native module

        self.class_names: list[str] = json.loads(Path(class_names_path).read_text(encoding="utf-8"))
        self._interpreter = Interpreter(model_path=str(model_path))
        self._interpreter.allocate_tensors()
        self._input = self._interpreter.get_input_details()[0]
        self._output = self._interpreter.get_output_details()[0]
        self._lock = threading.Lock()

        n_out = int(self._output["shape"][-1])
        if n_out != len(self.class_names):
            raise ValueError(f"Model has {n_out} outputs but class_names.json lists {len(self.class_names)} classes")

        self.infos: list[DiseaseInfo] = [get_info(c) for c in self.class_names]
        self._healthy_mask = np.array([i.is_healthy for i in self.infos])
        self._not_leaf_mask = np.array([not i.is_leaf for i in self.infos])

        info = {}
        if info_path and Path(info_path).is_file():
            info = json.loads(Path(info_path).read_text(encoding="utf-8"))
        self.model_version: str = info.get("model_version", "unknown")

    @property
    def crops(self) -> list[str]:
        return sorted({i.crop for i in self.infos if i.is_leaf})

    def predict_array(self, x: np.ndarray) -> np.ndarray:
        """x: float32 (1, 224, 224, 3) in 0-255 -> probabilities (num_classes,)."""
        with self._lock:
            self._interpreter.set_tensor(self._input["index"], x.astype(np.float32, copy=False))
            self._interpreter.invoke()
            probs = self._interpreter.get_tensor(self._output["index"])[0].copy()
        return probs.astype(np.float64)

    def predict(self, data: bytes) -> PredictionResult:
        img, meta = load_rgb(data)  # raises InvalidImageError for bad input
        return self.predict_image(img, meta)

    def predict_image(self, img: Image.Image, meta: ImageMeta) -> PredictionResult:
        x = to_model_input(img)
        start = time.perf_counter()
        probs = self.predict_array(x)
        elapsed_ms = (time.perf_counter() - start) * 1000

        order = np.argsort(probs)[::-1]
        top = int(order[0])
        top3 = [
            ClassProbability(self.class_names[i], self.infos[i].display_name, float(probs[i]))
            for i in order[:3]
        ]
        return PredictionResult(
            label=self.class_names[top],
            info=self.infos[top],
            confidence=float(probs[top]),
            p_healthy=float(probs[self._healthy_mask].sum()),
            p_not_leaf=float(probs[self._not_leaf_mask].sum()),
            top3=top3,
            probabilities=probs,
            image=meta,
            inference_ms=round(elapsed_ms, 1),
        )
