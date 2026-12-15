"""AWS credentials for the app - without storing any AWS keys.

On Vercel (keyless, recommended):
    Vercel adds a short-lived OIDC token to every function request (header `x-vercel-oidc-token`).
    AWS trusts Vercel as an identity provider, so we exchange that token for temporary credentials
    of an IAM role (STS AssumeRoleWithWebIdentity). Needs env var AWS_ROLE_ARN.

Locally:
    Without AWS_ROLE_ARN, boto3's normal credential chain is used (e.g. `aws configure` / AWS CLI profile).
"""
from __future__ import annotations

import logging
import os
import threading

log = logging.getLogger(__name__)

_token_lock = threading.Lock()
_latest_token: str | None = None


def remember_token(token: str | None) -> None:
    """Called for every request (see app.main middleware). Keeps the newest Vercel OIDC token."""
    global _latest_token
    if token and token.count(".") == 2:  # a JWT: header.payload.signature
        with _token_lock:
            _latest_token = token


def current_token() -> str | None:
    with _token_lock:
        return _latest_token or os.getenv("VERCEL_OIDC_TOKEN") or None


def make_session(region: str, role_arn: str | None = None, sts_client=None):
    """A boto3 Session. With role_arn: credentials come from the Vercel OIDC token and refresh automatically."""
    import boto3

    if not role_arn:
        return boto3.Session(region_name=region)

    import botocore.session
    from botocore import UNSIGNED
    from botocore.config import Config
    from botocore.credentials import DeferredRefreshableCredentials

    # AssumeRoleWithWebIdentity is authenticated by the token itself, so the STS call is unsigned.
    sts = sts_client or boto3.client("sts", region_name=region, config=Config(signature_version=UNSIGNED))

    def fetch() -> dict:
        token = current_token()
        if not token:
            raise RuntimeError("No Vercel OIDC token available (is OIDC enabled for this Vercel project?)")
        creds = sts.assume_role_with_web_identity(
            RoleArn=role_arn, RoleSessionName="plant-disease-web", WebIdentityToken=token, DurationSeconds=3600,
        )["Credentials"]
        log.info("Obtained temporary AWS credentials for %s (expire %s)", role_arn, creds["Expiration"])
        return {"access_key": creds["AccessKeyId"], "secret_key": creds["SecretAccessKey"],
                "token": creds["SessionToken"], "expiry_time": creds["Expiration"].isoformat()}

    core = botocore.session.get_session()
    core._credentials = DeferredRefreshableCredentials(refresh_using=fetch, method="vercel-oidc")
    return boto3.Session(botocore_session=core, region_name=region)
