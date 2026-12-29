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
                        lambda to, name, partners, match, joined=True: box["confirmations"].append(to))
    box["passes"] = []
    monkeypatch.setattr(emails, "pass_active",
                        lambda to, until, per_day, total=60: box["passes"].append((to, until, per_day)))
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
    # No session: /api/me answers as a visitor (ADR-0017); actions still need one.
    assert json.loads(call(api, "GET /api/me")["body"])["guest"] is True
    assert call(api, "POST /api/uploads", cookies=["yv_session=" + "a" * 43])["statusCode"] == 401
    assert call(api, "POST /api/pass/checkout", {})["statusCode"] == 401


def test_logout_ends_the_session(sent):
    cookies = sign_in(sent)
    call(api, "POST /api/auth/logout", cookies=cookies)
    assert json.loads(call(api, "GET /api/me", cookies=cookies)["body"])["email"] is None
    assert call(api, "POST /api/uploads", cookies=cookies)["statusCode"] == 401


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


# ---------- Project Pass ----------

import passes  # noqa: E402

LINK = "https://buy.stripe.com/test_abc123"


@pytest.fixture
def pass_on_sale(sent, monkeypatch):
    monkeypatch.setenv("PASS_LINK_PARAM", "/yardviz/pass-payment-link")
    monkeypatch.setenv("PASS_DESIGNS_PER_DAY", "10")
    boto3.client("ssm", region_name=REGION).put_parameter(
        Name="/yardviz/pass-payment-link", Value=LINK, Type="String")
    passes._link.update(value=None, checked=0)
    return sent


def me_of(cookies):
    return json.loads(call(api, "GET /api/me", cookies=cookies)["body"])


def test_pass_not_offered_without_a_payment_link(sent, monkeypatch):
    monkeypatch.setenv("PASS_LINK_PARAM", "/yardviz/pass-payment-link")
    passes._link.update(value=None, checked=0)
    cookies = sign_in(sent)
    assert me_of(cookies)["pass"]["available"] is False
    response = call(api, "POST /api/pass/checkout", cookies=cookies)
    assert response["statusCode"] == 503


def test_pass_link_must_be_a_stripe_link(sent, monkeypatch):
    monkeypatch.setenv("PASS_LINK_PARAM", "/yardviz/pass-payment-link")
    boto3.client("ssm", region_name=REGION).put_parameter(
        Name="/yardviz/pass-payment-link", Value="off", Type="String")
    passes._link.update(value=None, checked=0)
    assert me_of(sign_in(sent))["pass"]["available"] is False


def test_checkout_needs_sign_in_and_returns_link_with_order(pass_on_sale):
    assert call(api, "POST /api/pass/checkout")["statusCode"] == 401
    cookies = sign_in(pass_on_sale)
    me = me_of(cookies)
    assert me["pass"]["available"] is True and me["pass"]["active_until"] is None
    assert me["pass"]["price"] == "$29" and me["daily_limit"] == 3
    url = json.loads(call(api, "POST /api/pass/checkout", cookies=cookies)["body"])["url"]
    assert url.startswith(LINK + "?client_reference_id=")
    assert "locked_prefilled_email=owner%40example.com" in url
    order_id = url.split("client_reference_id=")[1].split("&")[0]
    order = api.table().get_item(Key={"pk": f"ORDER#{order_id}"})["Item"]
    assert order["owner"] == email_id(EMAIL) and order["status"] == "open" and "expires_at" in order


def test_grant_raises_limit_and_is_applied_once(pass_on_sale):
    cookies = sign_in(pass_on_sale)
    url = json.loads(call(api, "POST /api/pass/checkout", cookies=cookies)["body"])["url"]
    order_id = url.split("client_reference_id=")[1].split("&")[0]

    first = passes.grant(order_id=order_id, payment_ref="pi_test_1")
    assert first["already"] is False and first["email"] == EMAIL.lower()
    again = passes.grant(order_id=order_id)
    assert again["already"] is True and again["pass_until"] == first["pass_until"]

    order = api.table().get_item(Key={"pk": f"ORDER#{order_id}"})["Item"]
    assert order["status"] == "paid" and order["payment_ref"] == "pi_test_1" and "expires_at" not in order
    me = me_of(cookies)
    assert me["daily_limit"] == 10 and me["designs_left_today"] == 10
    assert me["pass"]["active_until"] == first["pass_until"] and me["pass"]["active_until_label"]
    # An active pass can't be bought again.
    assert call(api, "POST /api/pass/checkout", cookies=cookies)["statusCode"] == 400


def test_pass_holder_can_go_past_the_free_limit(pass_on_sale):
    cookies = sign_in(pass_on_sale)
    for _ in range(3):
        assert new_design(cookies)["statusCode"] == 200
    blocked = call(api, "POST /api/uploads", cookies=cookies)
    assert blocked["statusCode"] == 400 and "Project Pass" in json.loads(blocked["body"])["error"]
    passes.grant(user_pk=email_id(EMAIL))
    assert new_design(cookies)["statusCode"] == 200
    assert me_of(cookies)["designs_left_today"] == 6


def test_expired_or_revoked_pass_falls_back_to_free_limit(pass_on_sale, monkeypatch):
    cookies = sign_in(pass_on_sale)
    passes.grant(user_pk=email_id(EMAIL), pass_days=30)
    assert me_of(cookies)["daily_limit"] == 10
    passes.revoke(email_id(EMAIL))
    assert me_of(cookies)["daily_limit"] == 3 and me_of(cookies)["pass"]["active_until"] is None


def test_grant_extends_a_running_pass_and_rejects_bad_orders(pass_on_sale):
    sign_in(pass_on_sale)
    first = passes.grant(user_pk=email_id(EMAIL), pass_days=30)
    second = passes.grant(user_pk=email_id(EMAIL), pass_days=30)
    assert second["pass_until"] - first["pass_until"] == 30 * 86400
    with pytest.raises(passes.PassError):
        passes.grant(order_id="not-an-order")
    with pytest.raises(passes.PassError):
        passes.grant(order_id="0" * 32)
    with pytest.raises(passes.PassError):
        passes.grant(user_pk=email_id("nobody@example.com"))


# ---------- back from checkout: confirming with Stripe ----------

SESSION = "cs_test_a1B2c3D4e5F6g7H8"


@pytest.fixture
def stripe_ready(pass_on_sale, monkeypatch):
    monkeypatch.setenv("STRIPE_KEY_PARAM", "/yardviz/stripe-secret-key")
    boto3.client("ssm", region_name=REGION).put_parameter(
        Name="/yardviz/stripe-secret-key", Value="rk_test_abc123XYZ", Type="SecureString")
    passes._stripe_key.update(value=None, loaded=0)
    return pass_on_sale


def checkout_order(cookies):
    url = json.loads(call(api, "POST /api/pass/checkout", cookies=cookies)["body"])["url"]
    return url.split("client_reference_id=")[1].split("&")[0]


def confirm(cookies, session_id=SESSION):
    return call(api, "POST /api/pass/confirm", cookies=cookies, body={"session_id": session_id})


def stripe_says(monkeypatch, **session):
    seen = {}

    def fake(session_id, key):
        seen.update(session_id=session_id, key=key)
        return session
    monkeypatch.setattr(passes, "fetch_session", fake)
    return seen


def test_confirm_turns_pass_on_when_stripe_says_paid(stripe_ready, monkeypatch):
    cookies = sign_in(stripe_ready)
    order_id = checkout_order(cookies)
    seen = stripe_says(monkeypatch, status="complete", payment_status="paid",
                       client_reference_id=order_id, payment_intent="pi_test_9")
    response = confirm(cookies)
    assert json.loads(response["body"]) == {"status": "active"}
    assert seen == {"session_id": SESSION, "key": "rk_test_abc123XYZ"}
    assert len(stripe_ready["passes"]) == 1
    to, until_label, per_day = stripe_ready["passes"][0]
    assert to == EMAIL.lower() and per_day == 10 and until_label
    me = me_of(cookies)
    assert me["pass"]["active_until"] and me["pass"]["pending"] is False and me["daily_limit"] == 10
    order = api.table().get_item(Key={"pk": f"ORDER#{order_id}"})["Item"]
    assert order["status"] == "paid" and order["payment_ref"] == "pi_test_9"
    # Coming back to the page again changes nothing and sends no second email.
    assert json.loads(confirm(cookies)["body"]) == {"status": "active"}
    assert len(stripe_ready["passes"]) == 1


def test_confirm_without_a_stripe_key_marks_pending(pass_on_sale):
    cookies = sign_in(pass_on_sale)
    checkout_order(cookies)
    assert json.loads(confirm(cookies)["body"]) == {"status": "pending"}
    me = me_of(cookies)
    assert me["pass"]["pending"] is True and me["pass"]["active_until"] is None and me["daily_limit"] == 3
    # Turning it on by hand clears "pending".
    passes.grant(user_pk=email_id(EMAIL))
    me = me_of(cookies)
    assert me["pass"]["pending"] is False and me["pass"]["active_until"]


@pytest.mark.parametrize("session", [
    {"status": "open", "payment_status": "unpaid"},
    {"status": "complete", "payment_status": "unpaid"},
])
def test_confirm_does_not_grant_unpaid_sessions(stripe_ready, monkeypatch, session):
    cookies = sign_in(stripe_ready)
    order_id = checkout_order(cookies)
    stripe_says(monkeypatch, client_reference_id=order_id, **session)
    assert json.loads(confirm(cookies)["body"]) == {"status": "pending"}
    assert me_of(cookies)["pass"]["active_until"] is None


def test_confirm_does_not_grant_someone_elses_order(stripe_ready, monkeypatch):
    cookies = sign_in(stripe_ready)
    other = "f" * 32
    api.table().put_item(Item={"pk": f"ORDER#{other}", "owner": email_id("other@example.com"), "status": "open"})
    stripe_says(monkeypatch, status="complete", payment_status="paid", client_reference_id=other)
    assert json.loads(confirm(cookies)["body"]) == {"status": "pending"}
    assert me_of(cookies)["pass"]["active_until"] is None


def test_confirm_rejects_bad_session_ids_and_needs_sign_in(stripe_ready):
    assert confirm(None)["statusCode"] == 401
    cookies = sign_in(stripe_ready)
    for bad in ["", "pi_123", "cs_test_<script>", "cs_live_" + "a" * 300]:
        assert confirm(cookies, bad)["statusCode"] == 400


def test_failed_pass_email_does_not_undo_the_pass(stripe_ready, monkeypatch):
    cookies = sign_in(stripe_ready)
    order_id = checkout_order(cookies)
    stripe_says(monkeypatch, status="complete", payment_status="paid", client_reference_id=order_id)

    def broken(*args):
        raise RuntimeError("SES sandbox")
    monkeypatch.setattr(emails, "pass_active", broken)
    assert json.loads(confirm(cookies)["body"]) == {"status": "active"}
    assert me_of(cookies)["pass"]["active_until"]


def _limits(monkeypatch, total, kept):
    monkeypatch.setenv("DAILY_DESIGNS_TOTAL", str(total))
    monkeypatch.setenv("DAILY_DESIGNS_KEPT_FOR_PASS", str(kept))


def test_some_designs_are_kept_for_pass_buyers(sent, monkeypatch):
    """ADR-0037: free visitors can't use up the day for someone who paid."""
    _limits(monkeypatch, 3, 1)
    free, other, buyer = sign_in(sent), sign_in(sent, "second@example.com"), sign_in(sent, "buyer@example.com")
    passes.grant(user_pk=email_id("buyer@example.com"))
    assert new_design(free)["statusCode"] == new_design(other)["statusCode"] == 200
    response = new_design(free)
    assert response["statusCode"] == 400 and "free designs" in json.loads(response["body"])["error"]
    assert new_design(buyer)["statusCode"] == 200                        # the refused one gave its place back
    response = new_design(buyer)                                         # the total holds for everyone
    assert response["statusCode"] == 400 and "today's limit" in json.loads(response["body"])["error"]


def test_a_pass_with_no_designs_left_uses_the_free_part(sent, monkeypatch):
    _limits(monkeypatch, 2, 2)
    monkeypatch.setenv("PASS_TOTAL_DESIGNS", "1")
    buyer = sign_in(sent, "buyer@example.com")
    passes.grant(user_pk=email_id("buyer@example.com"))
    assert new_design(buyer)["statusCode"] == 200
    assert new_design(buyer)["statusCode"] == 400
