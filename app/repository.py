"""Storage for prediction history and user feedback (Repository pattern).

- MongoRepository     : MongoDB Atlas (used when MONGODB_URI is set)
- DynamoRepository    : Amazon DynamoDB (used when DYNAMODB_TABLE is set)
- NullRepository      : no database; the app still predicts, history is disabled
- InMemoryRepository  : used by the automated tests

All four have the same methods, so the API code never knows which database is behind it.
Uploaded images are never stored - only the prediction metadata.
"""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from collections import Counter
from decimal import Decimal
from typing import Any, Protocol

log = logging.getLogger(__name__)

HISTORY_FIELDS = ("created_at", "verdict", "verdict_confidence", "label", "display_name",
                  "crop", "confidence", "low_confidence", "feedback")


class PredictionRepository(Protocol):
    enabled: bool
    backend: str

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
    backend = "none"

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
    backend = "memory"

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
    backend = "mongodb"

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


# ---------------------------------------------------------------- Amazon DynamoDB
def _to_dynamo(value: Any) -> Any:
    """DynamoDB stores numbers as Decimal and has no date type: convert floats and datetimes, drop None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dt.datetime):
        return value.astimezone(dt.timezone.utc).isoformat(timespec="microseconds")
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items() if v is not None}
    if isinstance(value, (list, tuple)):
        return [_to_dynamo(v) for v in value]
    return value


def _from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() and value.as_tuple().exponent >= 0 else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    return value


class DynamoRepository:
    """Table design (single table, on-demand capacity):

    - partition key `id` (string)                        -> get / update one prediction
    - global secondary index `by_created_at`:
      partition key `gsi_pk` (always "PRED"), sort key `created_at` (ISO-8601 UTC string)
                                                         -> newest predictions first
    Statistics use a Scan of three small attributes: fine for a student project with thousands of rows;
    at large scale you would keep running counters instead.
    """

    enabled = True
    backend = "dynamodb"
    INDEX = "by_created_at"
    GSI_PK = "PRED"

    def __init__(self, table_name: str, region: str, session=None):
        import boto3
        from botocore.config import Config

        session = session or boto3.Session(region_name=region)
        cfg = Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 2, "mode": "standard"})
        self._table = session.resource("dynamodb", region_name=region, config=cfg).Table(table_name)
        self.table_name = table_name

    def save(self, record):
        pid = uuid.uuid4().hex
        item = _to_dynamo(dict(record, id=pid, gsi_pk=self.GSI_PK))
        self._table.put_item(Item=item)
        return pid

    def recent(self, limit):
        from boto3.dynamodb.conditions import Key

        res = self._table.query(IndexName=self.INDEX, KeyConditionExpression=Key("gsi_pk").eq(self.GSI_PK),
                                ScanIndexForward=False, Limit=limit)
        items = [_from_dynamo(i) for i in res.get("Items", [])]
        return [{"id": i["id"], **{k: i.get(k) for k in HISTORY_FIELDS}} for i in items]

    def add_feedback(self, prediction_id, correct, actual_label):
        from botocore.exceptions import ClientError

        if not prediction_id or len(prediction_id) > 64:
            return False
        try:
            self._table.update_item(
                Key={"id": prediction_id},
                UpdateExpression="SET #fb = :fb",
                ConditionExpression="attribute_exists(#id)",
                ExpressionAttributeNames={"#fb": "feedback", "#id": "id"},
                ExpressionAttributeValues={":fb": _to_dynamo(_feedback_doc(correct, actual_label))},
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def stats(self):
        records, kwargs = [], {
            "ProjectionExpression": "#v, #d, #fb",
            "ExpressionAttributeNames": {"#v": "verdict", "#d": "display_name", "#fb": "feedback"},
        }
        while True:
            res = self._table.scan(**kwargs)
            records += [_from_dynamo(i) for i in res.get("Items", [])]
            if "LastEvaluatedKey" not in res:
                break
            kwargs["ExclusiveStartKey"] = res["LastEvaluatedKey"]
        return _stats_from(records)

    def status(self):
        try:
            self._table.meta.client.describe_table(TableName=self.table_name)
            return "connected"
        except Exception as exc:  # credentials, permissions or network problem
            log.warning("DynamoDB check failed: %s", exc)
            return "error"
