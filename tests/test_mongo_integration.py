"""Optional test against your real MongoDB Atlas cluster.

Runs only when MONGODB_URI is set (environment variable or .env file).
Uses a separate collection (predictions_test) and deletes what it creates.
"""
import datetime as dt

import pytest

from app import config

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not config.MONGODB_URI, reason="MONGODB_URI not set - skipping Atlas integration test"),
]


def test_mongo_repository_round_trip():
    from app.repository import MongoRepository

    repo = MongoRepository(config.MONGODB_URI, config.MONGODB_DB, collection="predictions_test")
    assert repo.status() == "connected"
    record = {"created_at": dt.datetime.now(dt.timezone.utc), "verdict": "diseased", "verdict_confidence": 0.99,
              "label": "Tomato_Early_blight", "display_name": "Tomato — Early blight", "crop": "Tomato",
              "confidence": 0.98, "low_confidence": False, "feedback": None}
    pid = repo.save(record)
    try:
        assert repo.recent(5)[0]["id"] == pid
        assert repo.add_feedback(pid, True, None) is True
        assert repo.add_feedback("000000000000000000000000", True, None) is False
        assert repo.add_feedback("not-an-object-id", True, None) is False
        stats = repo.stats()
        assert stats["total"] >= 1 and stats["feedback"]["total"] >= 1
    finally:
        from bson import ObjectId
        repo._col.delete_one({"_id": ObjectId(pid)})
