"""DynamoDB storage, tested against a simulated AWS (moto) - no real AWS account or network needed."""
import datetime as dt
from decimal import Decimal

import boto3
import pytest
from botocore.stub import Stubber
from moto import mock_aws

from app import aws_auth
from app.repository import DynamoRepository, _from_dynamo, _to_dynamo

from .conftest import model_label, sample_bytes, upload

TABLE = "plant-disease-predictions-test"
REGION = "us-east-1"


def create_table():
    """Same table design as docs/deployment.md (section E)."""
    boto3.client("dynamodb", region_name=REGION).create_table(
        TableName=TABLE,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"},
                              {"AttributeName": "gsi_pk", "AttributeType": "S"},
                              {"AttributeName": "created_at", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        GlobalSecondaryIndexes=[{
            "IndexName": "by_created_at",
            "KeySchema": [{"AttributeName": "gsi_pk", "KeyType": "HASH"},
                          {"AttributeName": "created_at", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "ALL"},
        }],
    )


@pytest.fixture
def dynamo(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                 "AWS_SESSION_TOKEN": "testing", "AWS_DEFAULT_REGION": REGION}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        create_table()
        yield DynamoRepository(TABLE, REGION)


def record(label="Tomato_Early_blight", verdict="diseased", minutes=0, confidence=0.98):
    return {"created_at": dt.datetime(2026, 12, 15, 10, 0, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=minutes),
            "verdict": verdict, "verdict_confidence": 0.99, "label": label, "display_name": f"Tomato — {label}",
            "crop": "Tomato", "confidence": confidence, "low_confidence": False,
            "top3": [{"label": label, "confidence": confidence}],
            "image": {"width": 512, "height": 384, "bytes": 65000, "type": "image/jpeg"}, "feedback": None}


# ---------------------------------------------------------------- conversions
def test_values_round_trip_through_dynamodb_types():
    original = {"a": 0.25, "n": 3, "flag": True, "none": None, "nested": [{"x": 1.5}],
                "when": dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt.timezone.utc)}
    stored = _to_dynamo(original)
    assert stored["a"] == Decimal("0.25") and "none" not in stored and stored["flag"] is True
    assert stored["when"] == "2026-01-02T03:04:05.000000+00:00"
    back = _from_dynamo(stored)
    assert back["a"] == 0.25 and back["n"] == 3 and isinstance(back["n"], int) and back["nested"][0]["x"] == 1.5


# ---------------------------------------------------------------- repository
def test_status_and_backend(dynamo):
    assert dynamo.status() == "connected" and dynamo.backend == "dynamodb"


def test_save_and_recent_newest_first(dynamo):
    ids = [dynamo.save(record(minutes=m)) for m in (0, 5, 2)]
    items = dynamo.recent(10)
    assert [i["id"] for i in items] == [ids[1], ids[2], ids[0]]
    assert items[0]["confidence"] == 0.98 and items[0]["created_at"].startswith("2026-12-15T10:05")
    assert dynamo.recent(2)[1]["id"] == ids[2]


def test_feedback(dynamo):
    pid = dynamo.save(record())
    assert dynamo.add_feedback(pid, False, "Tomato_Late_blight") is True
    assert dynamo.recent(1)[0]["feedback"]["actual_label"] == "Tomato_Late_blight"
    assert dynamo.add_feedback("0" * 32, True, None) is False      # unknown id
    assert dynamo.add_feedback("", True, None) is False              # empty id


def test_stats(dynamo):
    a = dynamo.save(record(verdict="healthy", label="healthy"))
    dynamo.save(record())
    dynamo.save(record(minutes=1))
    dynamo.add_feedback(a, True, None)
    s = dynamo.stats()
    assert (s["total"], s["healthy"], s["diseased"]) == (3, 1, 2)
    assert s["top_labels"][0] == {"label": "Tomato — Tomato_Early_blight", "count": 2}
    assert s["feedback"] == {"total": 1, "correct": 1, "accuracy": 1.0}


def test_status_reports_error_for_missing_table(dynamo):
    assert DynamoRepository("no-such-table", REGION).status() == "error"


def test_full_api_flow_with_dynamodb(dynamo):
    from fastapi.testclient import TestClient

    from app.main import app, get_repository
    app.dependency_overrides[get_repository] = lambda: dynamo
    try:
        c = TestClient(app)
        body = upload(c, sample_bytes("tomato-late-blight")).json()
        assert body["saved"] is True
        assert c.post(f"/api/predictions/{body['id']}/feedback",
                      json={"correct": False, "actual_label": model_label("Tomato_Early_blight")}).json() == {"ok": True}
        hist = c.get("/api/history").json()
        assert hist["enabled"] and hist["items"][0]["id"] == body["id"]
        assert hist["items"][0]["feedback"]["correct"] is False
        assert c.get("/api/stats").json()["total"] == 1
        health = c.get("/api/health").json()
        assert (health["database"], health["database_backend"]) == ("connected", "dynamodb")
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------- keyless credentials (Vercel OIDC -> IAM role)
@pytest.fixture
def clean_token(monkeypatch):
    monkeypatch.delenv("VERCEL_OIDC_TOKEN", raising=False)
    monkeypatch.setattr(aws_auth, "_latest_token", None)


def test_only_jwt_shaped_tokens_are_kept(clean_token):
    aws_auth.remember_token("not-a-jwt")
    assert aws_auth.current_token() is None
    aws_auth.remember_token("aaa.bbb.ccc")
    assert aws_auth.current_token() == "aaa.bbb.ccc"


def test_oidc_token_is_exchanged_for_role_credentials(clean_token):
    from botocore import UNSIGNED
    from botocore.config import Config

    role = "arn:aws:iam::123456789012:role/plant-disease-vercel"
    sts = boto3.client("sts", region_name=REGION, config=Config(signature_version=UNSIGNED))
    stub = Stubber(sts)
    stub.add_response("assume_role_with_web_identity", {"Credentials": {
        "AccessKeyId": "ASIATESTKEY000000000", "SecretAccessKey": "secret", "SessionToken": "session",
        "Expiration": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)}},
        {"RoleArn": role, "RoleSessionName": "plant-disease-web", "WebIdentityToken": "aaa.bbb.ccc",
         "DurationSeconds": 3600})
    aws_auth.remember_token("aaa.bbb.ccc")
    with stub:
        creds = aws_auth.make_session(REGION, role, sts_client=sts).get_credentials().get_frozen_credentials()
    assert creds.access_key == "ASIATESTKEY000000000" and creds.token == "session"
    stub.assert_no_pending_responses()


def test_missing_oidc_token_gives_clear_error(clean_token):
    session = aws_auth.make_session(REGION, "arn:aws:iam::123456789012:role/x")
    with pytest.raises(RuntimeError, match="No Vercel OIDC token"):
        session.get_credentials().get_frozen_credentials()
