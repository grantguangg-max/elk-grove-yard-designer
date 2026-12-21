"""Shared helpers for the API and worker Lambdas: AWS clients, responses, ids."""
import hashlib
import json
from decimal import Decimal
import os
import time

import boto3
from botocore.config import Config

_clients = {}
_table = None

_DEFAULT_CONFIG = Config(
    signature_version="s3v4",
    s3={"addressing_style": "virtual"},
    retries={"max_attempts": 3, "mode": "standard"},
)
# Image generation can take 30-60 seconds.
_BEDROCK_CONFIG = Config(read_timeout=100, connect_timeout=10, retries={"max_attempts": 2, "mode": "standard"})


def region():
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-2"


def client(name, region_name=None):
    key = (name, region_name or region())
    if key not in _clients:
        config = _BEDROCK_CONFIG if name == "bedrock-runtime" else _DEFAULT_CONFIG
        extra = {}
        if name == "s3":
            # Regional endpoint, so presigned URLs work for a brand-new bucket
            # (the global endpoint can answer with a redirect, which breaks uploads).
            extra["endpoint_url"] = f"https://s3.{key[1]}.amazonaws.com"
        _clients[key] = boto3.client(name, region_name=key[1], config=config, **extra)
    return _clients[key]


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb", region_name=region()).Table(os.environ["TABLE_NAME"])
    return _table


def reset_clients():
    """For tests: forget cached clients so new mocks take effect."""
    global _table
    _clients.clear()
    _table = None


def now():
    return int(time.time())


def sha256(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def email_id(email):
    return sha256(email.strip().lower())


def today():
    return time.strftime("%Y-%m-%d", time.gmtime(now() - 8 * 3600))  # Pacific-ish day


def json_response(status, body, cookies=None):
    response = {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body, default=_json_default),
    }
    if cookies:
        response["cookies"] = cookies
    return response


def redirect(location, cookies=None):
    response = {
        "statusCode": 302,
        "headers": {"Location": location, "Cache-Control": "no-store"},
        "body": "",
    }
    if cookies:
        response["cookies"] = cookies
    return response


def _json_default(value):
    # DynamoDB returns numbers as Decimal.
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Not JSON serializable: {type(value)}")


def log(event_name, **fields):
    """Structured log line. Never pass personal data here."""
    print(json.dumps({"event": event_name, **fields}, default=str))


def esc(value):
    return (
        str(value).replace("&", "&amp;").replace("<", "&lt;")
        .replace(">", "&gt;").replace('"', "&quot;")
    )


def viewer_ip(event):
    """The visitor's IP address, as CloudFront saw it.

    Requests come through CloudFront, which appends the viewer's address to
    X-Forwarded-For; API Gateway may append CloudFront's own address after it.
    Anything before the viewer's entry was typed by the client and can't be
    trusted, so read from the right-hand end."""
    headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
    viewer = headers.get("cloudfront-viewer-address", "")
    if viewer:
        return viewer.rsplit(":", 1)[0].strip("[]")
    source = ((event.get("requestContext") or {}).get("http") or {}).get("sourceIp", "")
    chain = [part.strip() for part in headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if len(chain) > 1 and (not source or chain[-1] == source):
        chain.pop()
    return chain[-1] if chain else source
