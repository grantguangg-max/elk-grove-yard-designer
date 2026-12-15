"""API tests: sign-in, sessions, uploads, photo check, designs, variants, quotas, quotes."""
import json

import boto3
import pytest
from conftest import BUCKET, GOOD_CHECK, PREFS, REGION, call, make_jpeg

import api
import emails
import photo_check
from common import email_id

EMAIL = "Owner@Example.com"


@pytest.fixture
def sent(aws, monkeypatch):
    """Capture outgoing emails instead of calling SES; fake the photo-check model."""
    box = {"links": [], "quotes": [], "confirmations": [], "check": dict(GOOD_CHECK)}
    monkeypatch.setattr(emails, "sign_in_link", lambda to, link: box["links"].append((to, link)))
    monkeypatch.setattr(emails, "quote_request",
                        lambda to, name, req, design, before, after, reply_to: box["quotes"].append((to, req, design)))
    monkeypatch.setattr(emails, "quote_confirmation",
                        lambda to, name, partners, match: box["confirmations"].append(to))
    monkeypatch.setattr(photo_check, "moderate", lambda photo: None)
    monkeypatch.setattr(photo_check, "ask_model", lambda photo: box["check"])
    api._switch.update(value=None, checked=0)
    api._partners = None
    return box


def sign_in(sent, email=EMAIL):
    assert call(api, "POST /api/auth/start", {"email": email, "agree": True})["statusCode"] == 200
    link = sent["links"][-1][1]
    query = dict(p.split("=", 1) for p in link.split("?", 1)[1].split("&"))
    response = call(api, "GET /api/auth/verify", query=query)
    assert response["statusCode"] == 302 and response["headers"]["Location"] == "/design.html"
    cookie = response["cookies"][0]
    assert "HttpOnly" in cookie and "Secure" in cookie and "Path=/api" in cookie
    return [cookie.split(";")[0]]


def upload_and_check(cookies, photo=None):
    target = json.loads(call(api, "POST /api/uploads", cookies=cookies)["body"])
    boto3.client("s3", region_name=REGION).put_object(
        Bucket=BUCKET, Key=target["key"], Body=photo or make_jpeg(), ContentType="image/jpeg")
    response = call(api, "POST /api/photos/check", {"key": target["key"]}, cookies=cookies)
    return response, json.loads(response["body"])


def new_design(cookies, **change):
    _, checked = upload_and_check(cookies)
    return call(api, "POST /api/designs", {**PREFS, "photoId": checked["photoId"], **change}, cookies=cookies)


# ---------- sign-in ----------

def test_sign_in_flow_and_me(sent):
    cookies = sign_in(sent)
    me = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert me["email"] == EMAIL.lower() and me["designs_left_today"] == 3 and me["designs_enabled"] is True


def test_sign_in_requires_agreement_and_valid_email(sent):
    assert call(api, "POST /api/auth/start", {"email": EMAIL})["statusCode"] == 400
    assert call(api, "POST /api/auth/start", {"email": "nope", "agree": True})["statusCode"] == 400
    assert sent["links"] == []


def test_link_works_once_and_bad_links_fail(sent):
    call(api, "POST /api/auth/start", {"email": EMAIL, "agree": True})
    query = dict(p.split("=", 1) for p in sent["links"][0][1].split("?", 1)[1].split("&"))
    assert call(api, "GET /api/auth/verify", query=query)["statusCode"] == 302
    assert call(api, "GET /api/auth/verify", query=query)["headers"]["Location"] == "/verified.html?status=invalid"
    wrong = call(api, "GET /api/auth/verify", query={"id": query["id"], "t": "x" * 43})
    assert wrong["headers"]["Location"] == "/verified.html?status=invalid"


def test_returning_user_gets_a_new_link_after_cooldown(sent, monkeypatch):
    sign_in(sent)
    call(api, "POST /api/auth/start", {"email": EMAIL, "agree": True})
    assert len(sent["links"]) == 1
    later = api.now() + 120
    monkeypatch.setattr(api, "now", lambda: later)
    call(api, "POST /api/auth/start", {"email": EMAIL, "agree": True})
    assert len(sent["links"]) == 2
    user = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").get_item(Key={"pk": email_id(EMAIL)})["Item"]
    assert user["status"] == "verified" and "expires_at" not in user


def test_requests_without_a_session_are_rejected(sent):
    assert call(api, "GET /api/me")["statusCode"] == 401
    assert call(api, "POST /api/uploads", cookies=["yv_session=" + "a" * 43])["statusCode"] == 401


def test_logout_ends_the_session(sent):
    cookies = sign_in(sent)
    call(api, "POST /api/auth/logout", cookies=cookies)
    assert call(api, "GET /api/me", cookies=cookies)["statusCode"] == 401


# ---------- photo check ----------

def test_upload_returns_a_presigned_post_for_the_users_folder(sent):
    cookies = sign_in(sent)
    target = json.loads(call(api, "POST /api/uploads", cookies=cookies)["body"])
    assert target["url"].startswith(f"https://{BUCKET}.s3.{REGION}.amazonaws.com")
    assert target["key"].startswith("uploads/" + email_id(EMAIL)[:16] + "/")


def test_good_photo_is_cleaned_saved_and_prefills_choices(sent):
    cookies = sign_in(sent)
    response, body = upload_and_check(cookies)
    assert response["statusCode"] == 200 and body["verdict"] == "ok"
    assert body["prefill"]["sqft_low"] == 500 and body["prefill"]["keep_candidates"] == ["Large oak tree", "Brick walkway"]
    keys = [o["Key"] for o in boto3.client("s3", region_name=REGION).list_objects_v2(Bucket=BUCKET)["Contents"]]
    assert keys == [f"clean/{body['photoId']}.jpg"]  # upload deleted, metadata-free copy kept
    stored = boto3.client("s3", region_name=REGION).get_object(Bucket=BUCKET, Key=keys[0])["Body"].read()
    assert b"Exif" not in stored
    again = json.loads(call(api, "GET /api/photos/{id}", cookies=cookies, path={"id": body["photoId"]})["body"])
    assert again["photoId"] == body["photoId"] and "X-Amz-Signature" in again["photoUrl"]


def test_privacy_items_warn_but_do_not_block(sent):
    sent["check"] = {**GOOD_CHECK, "people_visible": True, "house_number_visible": True}
    cookies = sign_in(sent)
    _, body = upload_and_check(cookies)
    assert body["verdict"] == "warn" and body["privacy"] == ["people", "house_number"] and body["photoId"]


def test_not_a_yard_is_rejected_and_nothing_is_kept(sent):
    sent["check"] = {**GOOD_CHECK, "is_yard": False, "reason_if_not": "It shows a living room."}
    cookies = sign_in(sent)
    _, body = upload_and_check(cookies)
    assert body["verdict"] == "reject" and "living room" in body["message"] and "photoId" not in body
    assert "Contents" not in boto3.client("s3", region_name=REGION).list_objects_v2(Bucket=BUCKET)


def test_panorama_is_rejected_before_the_model(sent, monkeypatch):
    monkeypatch.setattr(photo_check, "ask_model", lambda photo: pytest.fail("model should not be called"))
    cookies = sign_in(sent)
    _, body = upload_and_check(cookies, make_jpeg(2400, 700))
    assert body["verdict"] == "reject"


def test_photo_check_daily_limit(sent, monkeypatch):
    monkeypatch.setenv("DAILY_PHOTO_CHECKS_PER_USER", "1")
    cookies = sign_in(sent)
    assert upload_and_check(cookies)[0]["statusCode"] == 200
    assert upload_and_check(cookies)[0]["statusCode"] == 400


# ---------- designs ----------

def test_create_design_queues_work_and_remembers_choices(aws, sent):
    cookies = sign_in(sent)
    response = new_design(cookies)
    assert response["statusCode"] == 200
    design_id = json.loads(response["body"])["id"]
    messages = boto3.client("sqs", region_name=REGION).receive_message(QueueUrl=aws["queue_url"])["Messages"]
    assert json.loads(messages[0]["Body"]) == {"id": design_id}
    status = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert status["status"] == "queued" and status["prefs"]["labels"]["style"] == "Pollinator cottage"
    me = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert me["designs"][0]["id"] == design_id and me["designs_left_today"] == 2
    assert me["last_prefs"]["style"] == "pollinator_cottage" and "keep" not in me["last_prefs"]


def test_keep_items_must_come_from_the_photo_check(sent):
    cookies = sign_in(sent)
    assert new_design(cookies, keep=["A gazebo"])["statusCode"] == 400


def test_cannot_use_someone_elses_photo_or_design(sent):
    owner = sign_in(sent)
    _, checked = upload_and_check(owner)
    design_id = json.loads(call(api, "POST /api/designs", {**PREFS, "photoId": checked["photoId"]}, cookies=owner)["body"])["id"]
    other = sign_in(sent, "other@example.com")
    assert call(api, "POST /api/designs", {**PREFS, "photoId": checked["photoId"]}, cookies=other)["statusCode"] == 400
    assert call(api, "GET /api/designs/{id}", cookies=other, path={"id": design_id})["statusCode"] == 400
    assert call(api, "GET /api/photos/{id}", cookies=other, path={"id": checked["photoId"]})["statusCode"] == 400


@pytest.mark.parametrize("change", [{"style": "jungle"}, {"area": "side"}, {"sqft": 10}, {"budget": "?"}])
def test_design_validation(sent, change):
    cookies = sign_in(sent)
    assert new_design(cookies, **change)["statusCode"] == 400


def test_daily_limit_per_user(sent):
    cookies = sign_in(sent)
    for _ in range(3):
        assert new_design(cookies)["statusCode"] == 200
    assert call(api, "POST /api/uploads", cookies=cookies)["statusCode"] == 400


def test_site_wide_daily_cap(sent, monkeypatch):
    monkeypatch.setenv("DAILY_DESIGNS_TOTAL", "1")
    first, second = sign_in(sent), sign_in(sent, "second@example.com")
    assert new_design(first)["statusCode"] == 200
    response = new_design(second)
    assert response["statusCode"] == 400 and "today's limit" in json.loads(response["body"])["error"]


def test_kill_switch_pauses_new_designs(sent):
    boto3.client("ssm", region_name=REGION).put_parameter(
        Name="/yardviz/designs-enabled", Value="false", Type="String", Overwrite=True)
    cookies = sign_in(sent)
    response = call(api, "POST /api/uploads", cookies=cookies)
    assert response["statusCode"] == 400 and "paused" in json.loads(response["body"])["error"]


def _finish(design_id):
    s3 = boto3.client("s3", region_name=REGION)
    s3.put_object(Bucket=BUCKET, Key=f"designs/{design_id}.jpg", Body=b"after")
    boto3.resource("dynamodb", region_name=REGION).Table("yardviz").update_item(
        Key={"pk": f"DESIGN#{design_id}"},
        UpdateExpression="SET #s = :d, design_key = :k, estimate = :e, analysis = :a",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":d": "done", ":k": f"designs/{design_id}.jpg",
                                   ":e": {"low": 11000, "high": 27000}, ":a": {"design_summary": "x"}},
    )


def finished_design(cookies):
    design_id = json.loads(new_design(cookies)["body"])["id"]
    _finish(design_id)
    return design_id


def test_variant_reuses_photo_and_choices_and_counts_quota(sent):
    cookies = sign_in(sent)
    design_id = finished_design(cookies)
    response = call(api, "POST /api/designs/{id}/variant", cookies=cookies, path={"id": design_id})
    assert response["statusCode"] == 200
    variant = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies,
                              path={"id": json.loads(response["body"])["id"]})["body"])
    original = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert variant["photo_id"] == original["photo_id"] and variant["prefs"] == original["prefs"]
    me = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert me["designs_left_today"] == 1


def test_done_design_returns_image_links(sent):
    cookies = sign_in(sent)
    design_id = finished_design(cookies)
    body = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert body["status"] == "done" and "X-Amz-Signature" in body["after_url"]


# ---------- quotes ----------

QUOTE = {"name": "Ana Homeowner", "zip": "95624", "phone": "916-555-0100", "timeline": "1-3 months",
         "matchMe": True, "consent": True}


def test_quote_request_emails_yardviz_with_preferences_and_confirms_once(sent):
    cookies = sign_in(sent)
    design_id = finished_design(cookies)
    response = call(api, "POST /api/designs/{id}/quote", QUOTE, cookies=cookies, path={"id": design_id})
    assert response["statusCode"] == 200
    to, request, design = sent["quotes"][0]
    assert to == "grant@yardviz.com" and design["prefs"]["budget"] == "5k_15k"
    assert sent["confirmations"] == [EMAIL.lower()]
    assert call(api, "POST /api/designs/{id}/quote", QUOTE, cookies=cookies, path={"id": design_id})["statusCode"] == 400


def test_quote_goes_to_picked_partners(sent, monkeypatch):
    monkeypatch.setattr(api, "_partners", [
        {"id": "green", "name": "Green Co", "email": "green@example.com"},
        {"id": "oak", "name": "Oak Co", "email": "oak@example.com"},
    ])
    cookies = sign_in(sent)
    design_id = finished_design(cookies)
    body = {**QUOTE, "matchMe": False, "partnerIds": ["oak"]}
    assert call(api, "POST /api/designs/{id}/quote", body, cookies=cookies, path={"id": design_id})["statusCode"] == 200
    assert sorted(q[0] for q in sent["quotes"]) == ["grant@yardviz.com", "oak@example.com"]
    assert "email" not in json.loads(call(api, "GET /api/partners")["body"])["partners"][0]


@pytest.mark.parametrize("change", [{"name": ""}, {"zip": "abc"}, {"consent": False}, {"matchMe": False}, {"phone": "call me"}])
def test_quote_validation(sent, change):
    cookies = sign_in(sent)
    design_id = finished_design(cookies)
    response = call(api, "POST /api/designs/{id}/quote", {**QUOTE, **change}, cookies=cookies, path={"id": design_id})
    assert response["statusCode"] == 400


def test_quote_email_renders_with_real_preferences(sent, monkeypatch):
    """Build the real MIME email (SES call captured) to catch template mistakes."""
    import importlib
    import emails as real_emails
    importlib.reload(real_emails)
    captured = []
    monkeypatch.setattr(real_emails, "send_with_attachments", lambda *a, **k: captured.append(a))
    from options import validate_prefs
    p = validate_prefs(PREFS, ["Large oak tree"])
    design = {"prefs": p, "estimate": {"low": 7500, "high": 18500}}
    request = {"name": "Ana", "email": "ana@example.com", "zip": "95624", "timeline": "1-3 months", "notes": ""}
    real_emails.quote_request("grant@yardviz.com", "", request, design, b"a", b"b", "ana@example.com")
    subject, text = captured[0][1], captured[0][2]
    assert "$5,000-$15,000" in subject and "Large oak tree" in text and "We love lavender" in text


def test_covered_photo_replaces_and_deletes_the_uncovered_one(sent):
    sent["check"] = {**GOOD_CHECK, "license_plate_visible": True}
    cookies = sign_in(sent)
    _, first = upload_and_check(cookies)
    target = json.loads(call(api, "POST /api/uploads", cookies=cookies)["body"])
    boto3.client("s3", region_name=REGION).put_object(Bucket=BUCKET, Key=target["key"], Body=make_jpeg())
    second = json.loads(call(api, "POST /api/photos/check",
                             {"key": target["key"], "replaces": first["photoId"]}, cookies=cookies)["body"])
    keys = [o["Key"] for o in boto3.client("s3", region_name=REGION).list_objects_v2(Bucket=BUCKET)["Contents"]]
    assert keys == [f"clean/{second['photoId']}.jpg"]
    assert call(api, "GET /api/photos/{id}", cookies=cookies, path={"id": first["photoId"]})["statusCode"] == 400


def test_photo_used_by_a_design_is_not_deleted_on_replace(sent):
    cookies = sign_in(sent)
    _, first = upload_and_check(cookies)
    call(api, "POST /api/designs", {**PREFS, "photoId": first["photoId"]}, cookies=cookies)
    target = json.loads(call(api, "POST /api/uploads", cookies=cookies)["body"])
    boto3.client("s3", region_name=REGION).put_object(Bucket=BUCKET, Key=target["key"], Body=make_jpeg())
    call(api, "POST /api/photos/check", {"key": target["key"], "replaces": first["photoId"]}, cookies=cookies)
    assert call(api, "GET /api/photos/{id}", cookies=cookies, path={"id": first["photoId"]})["statusCode"] == 200


def test_failed_email_does_not_start_the_cooldown(sent, monkeypatch):
    from botocore.exceptions import ClientError

    def reject(to, link):
        raise ClientError({"Error": {"Code": "MessageRejected", "Message": "not verified"}}, "SendEmail")
    monkeypatch.setattr(emails, "sign_in_link", reject)
    assert call(api, "POST /api/auth/start", {"email": EMAIL, "agree": True})["statusCode"] == 502
    monkeypatch.setattr(emails, "sign_in_link", lambda to, link: sent["links"].append((to, link)))
    assert call(api, "POST /api/auth/start", {"email": EMAIL, "agree": True})["statusCode"] == 200
    assert len(sent["links"]) == 1  # the retry right away actually sent
