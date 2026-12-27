"""Shared fixtures: mocked AWS (moto) with the same resources the stack creates."""
import io
import json
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "app"))

import common  # noqa: E402

REGION = "us-east-2"
BUCKET = "media-test"


@pytest.fixture
def aws(monkeypatch):
    env = {
        "AWS_DEFAULT_REGION": REGION, "AWS_REGION": REGION,
        "AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
        "TABLE_NAME": "yardviz", "MEDIA_BUCKET": BUCKET,
        "SENDER_EMAIL": "grant@yardviz.com", "NOTIFY_EMAIL": "grant@yardviz.com",
        "SITE_URL": "https://yardviz.com", "DAILY_DESIGNS_PER_USER": "3",
        "DAILY_DESIGNS_TOTAL": "20", "DESIGNS_SWITCH_PARAM": "/yardviz/designs-enabled",
        "DAILY_PHOTO_CHECKS_PER_USER": "15", "DAILY_PHOTO_CHECKS_TOTAL": "300",
        "TEXT_MODEL_ID": "text-model", "TEXT_MODEL_REGION": REGION,
        "GEMINI_MODEL": "gemini-test",
        "GEMINI_KEY_PARAM": "/yardviz/gemini-api-key",
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import funnel
    funnel.request_internal = False
    funnel._internal.update(pks=set(), at=0.0)
    with mock_aws():
        common.reset_clients()
        boto3.client("dynamodb", region_name=REGION).create_table(
            TableName="yardviz",
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        queue_url = boto3.client("sqs", region_name=REGION).create_queue(QueueName="designs")["QueueUrl"]
        monkeypatch.setenv("QUEUE_URL", queue_url)
        ses = boto3.client("ses", region_name=REGION)
        ses.verify_domain_identity(Domain="yardviz.com")
        boto3.client("ssm", region_name=REGION).put_parameter(
            Name="/yardviz/designs-enabled", Value="true", Type="String"
        )
        yield {"queue_url": queue_url}
        common.reset_clients()


def make_jpeg(width=800, height=600, gps=True):
    image = Image.new("RGB", (width, height), (90, 140, 80))
    buffer = io.BytesIO()
    exif = Image.Exif()
    if gps:
        exif[0x010F] = "PhoneMaker"          # camera make
        exif[0x8825] = {1: "N", 2: (38.0, 24.0, 30.0), 3: "W", 4: (121.0, 22.0, 15.0)}  # GPS
    image.save(buffer, "JPEG", exif=exif, quality=85)
    return buffer.getvalue()


def call(module, route, body=None, cookies=None, path=None, query=None):
    event = {"routeKey": route}
    if body is not None:
        event["body"] = json.dumps(body)
    if cookies:
        event["cookies"] = cookies
    if path:
        event["pathParameters"] = path
    if query:
        event["queryStringParameters"] = query
    return module.handler(event, None)


GOOD_CHECK = {
    "is_yard": True, "yard_fraction": 0.7, "area_guess": "front", "lighting": "good", "framing": "good",
    "obstruction": "", "sun_guess": "full_sun", "sqft_low": 500, "sqft_high": 700, "sqft_confidence": "medium",
    "sqft_basis": "two-car driveway", "has_lawn": True, "keep_candidates": ["Large oak tree", "Brick walkway"],
    "people_visible": False, "house_number_visible": False, "license_plate_visible": False,
    "summary": "A front lawn with an oak tree.", "tip": "", "reason_if_not": "",
}

PREFS = {"area": "front", "sqft": 600, "sqftFromEstimate": True, "style": "pollinator_cottage",
         "budget": "5k_15k", "uses": ["curb_appeal"], "features": ["path_walkway"],
         "keep": ["Large oak tree"], "lawn": "replace_all", "sun": "full_sun", "upkeep": "occasional",
         "colors": "cool", "avoid": ["pet_toxic"], "change": "balanced", "notes": "We love lavender"}
