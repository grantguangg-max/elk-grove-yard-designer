"""Share links: owner consent, public page, images, expiry, unsharing (ADR-0013)."""
import base64
import io
import json

import boto3
from conftest import BUCKET, REGION, call, make_jpeg
from PIL import Image
from test_api import new_design, sent, sign_in  # noqa: F401  (sent is a fixture)

import api
import sharing


def _done(design_id, before=True):
    s3 = boto3.client("s3", region_name=REGION)
    s3.put_object(Bucket=BUCKET, Key=f"designs/{design_id}.jpg", Body=make_jpeg(1200, 900, gps=False))
    values = {":d": "done", ":k": f"designs/{design_id}.jpg", ":wh": [1200, 900],
              ":e": {"low": 11000, "high": 27000},
              ":a": {"design_summary": "Drifts of <b>sage</b> and manzanita.",
                     "plants": [{"name": "Manzanita", "water": "very low", "why": "Evergreen"}]}}
    expr = "SET #s = :d, design_key = :k, image_size = :wh, estimate = :e, analysis = :a"
    if before:
        s3.put_object(Bucket=BUCKET, Key=f"designs/{design_id}-before.jpg", Body=make_jpeg(1200, 900, gps=False))
        values[":b"] = f"designs/{design_id}-before.jpg"
        expr += ", before_key = :b"
    boto3.resource("dynamodb", region_name=REGION).Table("yardviz").update_item(
        Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression=expr,
        ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues=values)


def _shared(sent, confirm=True):
    cookies = sign_in(sent)
    design_id = json.loads(new_design(cookies)["body"])["id"]
    _done(design_id)
    response = call(api, "POST /api/designs/{id}/share", {"confirm": confirm}, cookies=cookies, path={"id": design_id})
    return cookies, design_id, response


def _share_id(response):
    return json.loads(response["body"])["share"]["url"].rsplit("/", 1)[1]


def test_share_needs_the_privacy_confirmation(sent):
    _, _, response = _shared(sent, confirm=False)
    assert response["statusCode"] == 400 and "confirm" in json.loads(response["body"])["error"]


def test_share_link_works_and_is_reused(sent):
    cookies, design_id, response = _shared(sent)
    assert response["statusCode"] == 200
    share_id = _share_id(response)
    assert sharing.valid_id(share_id)
    again = call(api, "POST /api/designs/{id}/share", {"confirm": True}, cookies=cookies, path={"id": design_id})
    assert _share_id(again) == share_id
    design = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert design["share"]["url"] == f"https://yardviz.com/s/{share_id}" and design["shareable"] is True
    item = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").get_item(Key={"pk": f"SHARE#{share_id}"})["Item"]
    assert item["consent_text"] == sharing.SHARE_TEXT and item["expires_at"] > 0


def test_public_page_is_noindex_escaped_and_has_no_personal_data(sent):
    _, _, response = _shared(sent)
    share_id = _share_id(response)
    page = call(api, "GET /s/{id}", path={"id": share_id})
    body = page["body"]
    assert page["statusCode"] == 200 and page["headers"]["X-Robots-Tag"] == "noindex"
    assert '<meta name="robots" content="noindex">' in body
    assert "&lt;b&gt;sage&lt;/b&gt;" in body and "<b>sage" not in body
    assert "example.com" not in body.lower() and "Manzanita" in body
    assert f"/s/{share_id}/card.jpg" in body and "X-Amz" not in body


def test_public_images_including_pin_and_card(sent):
    _, _, response = _shared(sent)
    share_id = _share_id(response)
    sizes = {}
    for name in ("before.jpg", "after.jpg", "pin.jpg", "card.jpg"):
        r = call(api, "GET /s/{id}/{file}", path={"id": share_id, "file": name})
        assert r["statusCode"] == 200 and r["isBase64Encoded"] and r["headers"]["Content-Type"] == "image/jpeg"
        sizes[name] = Image.open(io.BytesIO(base64.b64decode(r["body"]))).size
    assert sizes["pin.jpg"] == (1000, 1500) and sizes["card.jpg"] == (1200, 630)
    bad = call(api, "GET /s/{id}/{file}", path={"id": share_id, "file": "clean.jpg"})
    assert bad["statusCode"] == 410


def test_unshare_and_expiry_turn_the_link_off(sent):
    cookies, design_id, response = _shared(sent)
    share_id = _share_id(response)
    call(api, "POST /api/designs/{id}/unshare", cookies=cookies, path={"id": design_id})
    assert call(api, "GET /s/{id}", path={"id": share_id})["statusCode"] == 410
    # Share again, then let the design expire: the page goes too.
    response = call(api, "POST /api/designs/{id}/share", {"confirm": True}, cookies=cookies, path={"id": design_id})
    share_id = _share_id(response)
    boto3.resource("dynamodb", region_name=REGION).Table("yardviz").update_item(
        Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET expires_at = :t", ExpressionAttributeValues={":t": 1})
    assert call(api, "GET /s/{id}", path={"id": share_id})["statusCode"] == 410
    assert call(api, "GET /s/{id}/{file}", path={"id": share_id, "file": "after.jpg"})["statusCode"] == 410


def test_only_the_owner_can_share_and_bad_ids_are_gone(sent):
    _, design_id, _ = _shared(sent)
    stranger = sign_in(sent, "someone@example.org")
    r = call(api, "POST /api/designs/{id}/share", {"confirm": True}, cookies=stranger, path={"id": design_id})
    assert r["statusCode"] == 400
    for bad in ("", "nothex!!!!!!", "abc", "../../etc"):
        assert call(api, "GET /s/{id}", path={"id": bad})["statusCode"] == 410


def test_older_designs_without_a_lined_up_before_cannot_be_shared(sent):
    cookies = sign_in(sent)
    design_id = json.loads(new_design(cookies)["body"])["id"]
    _done(design_id, before=False)
    r = call(api, "POST /api/designs/{id}/share", {"confirm": True}, cookies=cookies, path={"id": design_id})
    assert r["statusCode"] == 400 and "older design" in json.loads(r["body"])["error"]
