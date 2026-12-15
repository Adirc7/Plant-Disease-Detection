"""Storage for prediction history and user feedback (Repository pattern).

- MongoRepository     : MongoDB Atlas (used when MONGODB_URI is set)
- NullRepository      : no database; the app still predicts, history is disabled
- InMemoryRepository  : used by the automated tests

Uploaded images are never stored - only the prediction metadata.
"""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from collections import Counter
from typing import Any, Protocol

log = logging.getLogger(__name__)

HISTORY_FIELDS = ("created_at", "verdict", "verdict_confidence", "label", "display_name",
                  "crop", "confidence", "low_confidence", "feedback")


class PredictionRepository(Protocol):
    enabled: bool

    def save(self, record: dict[str, Any]) -> str | None: ...
    def recent(self, limit: int) -> list[dict[str, Any]]: ...
    def add_feedback(self, prediction_id: str, correct: bool, actual_label: str | None) -> bool: ...
    def stats(self) -> dict[str, Any]: ...
    def status(self) -> str: ...


def _feedback_doc(correct: bool, actual_label: str | None) -> dict[str, Any]:
    return {"correct": correct, "actual_label": actual_label, "at": dt.datetime.now(dt.timezone.utc)}


def _stats_from(records: list[dict[str, Any]]) -> dict[str, Any]:
    verdicts = Counter(r.get("verdict") for r in records)
    labels = Counter(r.get("display_name") for r in records)
    feedback = [r["feedback"] for r in records if r.get("feedback")]
    correct = sum(1 for f in feedback if f.get("correct"))
    return _stats_dict(len(records), verdicts.get("healthy", 0), verdicts.get("diseased", 0),
                       labels.most_common(10), len(feedback), correct)


def _stats_dict(total, healthy, diseased, top_labels, fb_total, fb_correct) -> dict[str, Any]:
    return {
        "total": total,
        "healthy": healthy,
        "diseased": diseased,
        "top_labels": [{"label": label, "count": n} for label, n in top_labels if label],
        "feedback": {
            "total": fb_total,
            "correct": fb_correct,
            "accuracy": round(fb_correct / fb_total, 4) if fb_total else None,
        },
    }


class NullRepository:
    enabled = False

    def save(self, record):
        return None

    def recent(self, limit):
        return []

    def add_feedback(self, prediction_id, correct, actual_label):
        return False

    def stats(self):
        return _stats_dict(0, 0, 0, [], 0, 0)

    def status(self):
        return "disabled"


class InMemoryRepository:
    enabled = True

    def __init__(self):
        self.records: list[dict[str, Any]] = []

    def save(self, record):
        rec = dict(record, id=uuid.uuid4().hex)
        self.records.append(rec)
        return rec["id"]

    def recent(self, limit):
        newest = sorted(self.records, key=lambda r: r["created_at"], reverse=True)[:limit]
        return [{"id": r["id"], **{k: r.get(k) for k in HISTORY_FIELDS}} for r in newest]

    def add_feedback(self, prediction_id, correct, actual_label):
        for r in self.records:
            if r["id"] == prediction_id:
                r["feedback"] = _feedback_doc(correct, actual_label)
                return True
        return False

    def stats(self):
        return _stats_from(self.records)

    def status(self):
        return "connected"


class MongoRepository:
    enabled = True

    def __init__(self, uri: str, db_name: str, collection: str = "predictions"):
        from pymongo import MongoClient

        # One client per process/function instance; short timeouts so a DB problem never hangs a request.
        self._client = MongoClient(uri, appname="plant-disease-web", maxPoolSize=5,
                                   serverSelectionTimeoutMS=5000, connectTimeoutMS=5000, socketTimeoutMS=10000)
        self._col = self._client[db_name][collection]
        self._indexes_ready = False

    def _ensure_indexes(self):
        if not self._indexes_ready:
            self._col.create_index([("created_at", -1)], name="created_at_desc")
            self._indexes_ready = True

    def save(self, record):
        self._ensure_indexes()
        return str(self._col.insert_one(dict(record)).inserted_id)

    def recent(self, limit):
        projection = {k: 1 for k in HISTORY_FIELDS}
        docs = self._col.find({}, projection).sort("created_at", -1).limit(limit)
        return [{"id": str(d.pop("_id")), **d} for d in docs]

    def add_feedback(self, prediction_id, correct, actual_label):
        from bson import ObjectId

        if not ObjectId.is_valid(prediction_id):
            return False
        res = self._col.update_one({"_id": ObjectId(prediction_id)},
                                   {"$set": {"feedback": _feedback_doc(correct, actual_label)}})
        return res.matched_count > 0

    def stats(self):
        pipeline = [{"$facet": {
            "total": [{"$count": "n"}],
            "verdicts": [{"$group": {"_id": "$verdict", "n": {"$sum": 1}}}],
            "labels": [{"$group": {"_id": "$display_name", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": 10}],
            "feedback": [{"$match": {"feedback": {"$ne": None}}},
                         {"$group": {"_id": None, "total": {"$sum": 1},
                                     "correct": {"$sum": {"$cond": ["$feedback.correct", 1, 0]}}}}],
        }}]
        res = next(self._col.aggregate(pipeline))
        verdicts = {v["_id"]: v["n"] for v in res["verdicts"]}
        fb = res["feedback"][0] if res["feedback"] else {"total": 0, "correct": 0}
        return _stats_dict(res["total"][0]["n"] if res["total"] else 0, verdicts.get("healthy", 0),
                           verdicts.get("diseased", 0), [(lab["_id"], lab["n"]) for lab in res["labels"]],
                           fb["total"], fb["correct"])

    def status(self):
        try:
            self._client.admin.command("ping")
            return "connected"
        except Exception as exc:  # pragma: no cover - depends on network
            log.warning("MongoDB ping failed: %s", exc)
            return "error"
