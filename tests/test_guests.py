"""v16 (ADR-0017): designs before email, saving them, the sample yard, design emails."""
import json
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ClientError
from conftest import BUCKET, PREFS, REGION, call, make_jpeg
from test_api import EMAIL, new_design, sent, sign_in  # noqa: F401  (fixture)

import api
import emails
import followups
import mailer
import worker
from common import email_id, now, table, today, viewer_ip


def guest_call(route, body=None, cookies=None, path=None, query=None, ip="203.0.113.7"):
    event = {"routeKey": route, "headers": {"x-forwarded-for": f"{ip}, 130.176.1.1"}}
    if body is not None:
        event["body"] = json.dumps(body)
    if cookies:
        event["cookies"] = cookies
    if path:
        event["pathParameters"] = path
    if query:
        event["queryStringParameters"] = query
    return api.handler(event, None)


def body_of(response):
    return json.loads(response["body"])


def guest_design(ip="203.0.113.7", cookies=None, **change):
    """Start as a guest (or keep going), upload, check and start a design."""
    upload = guest_call("POST /api/uploads", {"agree": True}, cookies=cookies, ip=ip)
    assert upload["statusCode"] == 200, upload["body"]
    cookies = cookies or [upload["cookies"][0].split(";")[0]]
    target = body_of(upload)
    boto3.client("s3", region_name=REGION).put_object(Bucket=BUCKET, Key=target["key"], Body=make_jpeg(),
                                                      ContentType="image/jpeg")
    checked = body_of(guest_call("POST /api/photos/check", {"key": target["key"]}, cookies=cookies, ip=ip))
    response = guest_call("POST /api/designs", {**PREFS, "photoId": checked["photoId"], **change}, cookies=cookies, ip=ip)
    return cookies, response


def done(design_id, owner=None):
    """Mark a design finished, as the worker would."""
    table().update_item(Key={"pk": f"DESIGN#{design_id}"},
                        UpdateExpression="SET #s = :d, estimate = :e, design_key = :k, before_key = :b",
                        ExpressionAttributeNames={"#s": "status"},
                        ExpressionAttributeValues={":d": "done", ":e": {"low": 9000, "high": 18000},
                                                   ":k": f"designs/{design_id}.jpg", ":b": f"designs/{design_id}-before.jpg"})


# ---------- the visitor's IP ----------

def test_viewer_ip_reads_from_the_trusted_end():
    spoofed = {"headers": {"x-forwarded-for": "6.6.6.6, 198.51.100.4, 130.176.1.1"},
               "requestContext": {"http": {"sourceIp": "130.176.1.1"}}}
    assert viewer_ip(spoofed) == "198.51.100.4"
    assert viewer_ip({"headers": {"cloudfront-viewer-address": "198.51.100.9:443"}}) == "198.51.100.9"
    assert viewer_ip({"requestContext": {"http": {"sourceIp": "198.51.100.1"}}}) == "198.51.100.1"


# ---------- guests ----------

def test_visitor_me_without_a_session(sent):  # noqa: F811
    me = body_of(guest_call("GET /api/me"))
    assert me["guest"] is True and me["email"] is None and me["designs_left_today"] == 1
    assert me["guest_started"] is False and me["signed_in_daily_limit"] == 3


def test_upload_needs_agreement_then_starts_a_guest(sent):  # noqa: F811
    assert guest_call("POST /api/uploads", {})["statusCode"] == 401
    response = guest_call("POST /api/uploads", {"agree": True})
    assert response["statusCode"] == 200 and "HttpOnly" in response["cookies"][0]
    assert body_of(response)["key"].startswith("uploads/g")


def test_guest_gets_one_design_then_the_save_message(sent):  # noqa: F811
    cookies, first = guest_design()
    assert first["statusCode"] == 200
    design_id = body_of(first)["id"]
    item = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    assert item["guest"] is True and item["owner"].startswith("GUEST#")
    assert int(item["expires_at"]) <= now() + api.GUEST_TTL
    me = body_of(guest_call("GET /api/me", cookies=cookies))
    assert me["guest"] and me["designs_left_today"] == 0 and me["designs"][0]["id"] == design_id
    second = guest_call("POST /api/uploads", {"agree": True}, cookies=cookies)
    assert second["statusCode"] == 400 and "Save it with your email to get 2 more today" in body_of(second)["error"]
    variant = guest_call("POST /api/designs/{id}/variant", {}, cookies=cookies, path={"id": design_id})
    done(design_id)
    variant = guest_call("POST /api/designs/{id}/variant", {}, cookies=cookies, path={"id": design_id})
    assert variant["statusCode"] == 400 and "Save it with your email" in body_of(variant)["error"]
    # The refused design doesn't use up a site-wide slot.
    assert int(table().get_item(Key={"pk": f"QUOTA#{today()}#ALL"})["Item"]["count"]) == 1


def test_guests_share_a_daily_pool(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_GUEST_DESIGNS_TOTAL", "1")
    assert guest_design(ip="198.51.100.1")[1]["statusCode"] == 200
    _, refused = guest_design(ip="198.51.100.2")
    assert refused["statusCode"] == 400 and "trial designs are all taken" in body_of(refused)["error"]
    assert int(table().get_item(Key={"pk": f"QUOTA#{today()}#ALL"})["Item"]["count"]) == 1
    assert body_of(guest_call("GET /api/me", ip="198.51.100.3"))["guest_pool_full"] is True


def test_guests_on_one_network_are_limited(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_GUEST_DESIGNS_PER_IP", "1")
    assert guest_design(ip="198.51.100.5")[1]["statusCode"] == 200
    _, refused = guest_design(ip="198.51.100.5")  # cookies cleared: a new guest, same network
    assert refused["statusCode"] == 400 and "your network" in body_of(refused)["error"]


def test_guests_cannot_share_quote_or_buy(sent):  # noqa: F811
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    done(design_id)
    assert guest_call("POST /api/designs/{id}/share", {"confirm": True}, cookies=cookies,
                      path={"id": design_id})["statusCode"] == 401
    assert guest_call("POST /api/pass/checkout", {}, cookies=cookies)["statusCode"] == 401
    assert guest_call("GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["statusCode"] == 200


def test_saving_moves_the_design_to_the_account(sent):  # noqa: F811
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    guest_pk = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]["owner"]
    assert guest_call("POST /api/auth/start", {"email": EMAIL, "agree": True, "updates": True},
                      cookies=cookies)["statusCode"] == 200
    link = sent["links"][-1][1]
    query = dict(p.split("=", 1) for p in link.split("?", 1)[1].split("&"))
    verified = guest_call("GET /api/auth/verify", query=query)
    assert verified["statusCode"] == 302 and verified["headers"]["Location"] == f"/design.html#d={design_id}"
    user_cookies = [verified["cookies"][0].split(";")[0]]

    design = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    assert design["owner"] == email_id(EMAIL) and "guest" not in design
    assert int(design["expires_at"]) == int(design["created_at"]) + api.DESIGN_TTL
    me = body_of(guest_call("GET /api/me", cookies=user_cookies))
    assert me["guest"] is False and me["designs_left_today"] == 2 and me["designs"][0]["id"] == design_id
    assert table().get_item(Key={"pk": guest_pk})["Item"]["status"] == "claimed"
    assert "claim_guest" not in table().get_item(Key={"pk": email_id(EMAIL)})["Item"]
    # The old guest cookie is just a visitor now.
    assert body_of(guest_call("GET /api/me", cookies=cookies))["guest_started"] is False


# ---------- the sample yard ----------

@pytest.fixture
def sample():
    s3 = boto3.client("s3", region_name=REGION)
    s3.put_object(Bucket=BUCKET, Key="samples/sample-yard.jpg", Body=make_jpeg(gps=False), ContentType="image/jpeg")
    check = {"verdict": "ok", "warnings": [], "privacy": [], "summary": "Sample", "tip": "", "size": "800x600",
             "prefill": {"area": "front", "sun": "full_sun", "sqft_low": 450, "sqft_high": 650, "has_lawn": True,
                         "keep_candidates": ["Young trees"]}}
    s3.put_object(Bucket=BUCKET, Key="samples/sample-yard.json", Body=json.dumps(check).encode())


def test_sample_yard_starts_a_guest_and_designs(sent, sample):  # noqa: F811
    response = guest_call("POST /api/sample", {"agree": True})
    result = body_of(response)
    assert response["statusCode"] == 200 and result["sample"] is True and result["prefill"]["sqft_low"] == 450
    cookies = [response["cookies"][0].split(";")[0]]
    photo = table().get_item(Key={"pk": f"PHOTO#{result['photoId']}"})["Item"]
    assert photo["sample"] is True and photo["owner"].startswith("GUEST#")
    boto3.client("s3", region_name=REGION).head_object(Bucket=BUCKET, Key=photo["clean_key"])
    design = guest_call("POST /api/designs", {**PREFS, "photoId": result["photoId"], "keep": ["Young trees"]},
                        cookies=cookies)
    assert design["statusCode"] == 200, design["body"]


def test_sample_yard_missing_says_so(sent):  # noqa: F811
    response = guest_call("POST /api/sample", {"agree": True})
    assert response["statusCode"] == 400 and "sample yard isn't available" in body_of(response)["error"]


# ---------- design emails ----------

@pytest.fixture
def mail(monkeypatch):
    box = {"ready": [], "plan": [], "last": [], "mode": "all", "address": "PO Box 1, Elk Grove, CA 95759"}
    monkeypatch.setattr(followups, "settings", lambda: (box["mode"], box["address"]))
    monkeypatch.setattr(emails, "design_ready", lambda to, facts, unsub: box["ready"].append((to, facts, unsub)))
    monkeypatch.setattr(emails, "followup_plan", lambda to, facts, unsub, addr: box["plan"].append((to, addr)))
    monkeypatch.setattr(emails, "followup_last", lambda to, facts, unsub, addr, deadline: box["last"].append((to, deadline)))
    return box


def make_user(updates=True, **extra):
    pk = email_id(EMAIL)
    table().put_item(Item={"pk": pk, "email": EMAIL.lower(), "status": "verified", "updates_opt_in": updates, **extra})
    return pk


def make_design(owner, design_id="d" * 32):
    t = now()
    table().put_item(Item={"pk": f"DESIGN#{design_id}", "owner": owner, "status": "done", "created_at": t,
                           "expires_at": t + api.DESIGN_TTL, "estimate": {"low": 9000, "high": 18000},
                           "prefs": {**PREFS, "labels": {"style": "Pollinator cottage", "area": "Front yard"}}})
    return table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]


def finished(owner, design_id="d" * 32):
    """The design finishes, and ten minutes pass without anyone opening it."""
    followups.design_done(make_design(owner, design_id))
    return waited(design_id)


def waited(design_id):
    return worker.handler({"Records": [{"messageId": "m", "attributes": {}, "body": json.dumps(
        {"id": design_id, "ready_email": True})}]}, None)


def let_a_day_pass(owner):
    table().update_item(Key={"pk": owner}, UpdateExpression="ADD ready_email_at :d", ExpressionAttributeValues={":d": -86400})


def test_ready_email_and_series_for_people_who_opted_in(aws, mail):
    owner = make_user(updates=True)
    finished(owner)
    assert mail["ready"][0][0] == EMAIL.lower() and "/api/unsubscribe?id=" in mail["ready"][0][2]
    assert mail["ready"][0][1]["rebate"] > 0 and mail["ready"][0][1]["url"].endswith("#d=" + "d" * 32)
    item = table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})["Item"]
    assert item["step"] == 2 and int(item["next_at"]) > now() + 86400

    assert mailer.handler({}, None)["sent"] == 0  # nothing due yet
    table().update_item(Key={"pk": item["pk"]}, UpdateExpression="SET next_at = :t", ExpressionAttributeValues={":t": 1})
    assert mailer.handler({}, None)["sent"] == 1 and mail["plan"][0][1].startswith("PO Box")
    item = table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})["Item"]
    assert item["step"] == 6
    table().update_item(Key={"pk": item["pk"]}, UpdateExpression="SET next_at = :t", ExpressionAttributeValues={":t": 1})
    assert mailer.handler({}, None)["sent"] == 1 and len(mail["last"]) == 1
    assert "Item" not in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})


def test_no_series_without_opt_in_address_or_when_ready_only(aws, mail):
    owner = make_user(updates=False)
    finished(owner)
    assert len(mail["ready"]) == 1 and "Item" not in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})
    make_user(updates=True)
    mail["address"] = ""
    finished(owner)
    assert "Item" not in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})
    make_user(updates=True)
    mail.update(address="PO Box 1", mode="ready")
    finished(owner)
    assert "Item" not in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})
    make_user(updates=True)
    mail["mode"] = "off"
    finished(owner)
    assert len(mail["ready"]) == 3  # off: no ready email either


def test_the_check_waits_ten_minutes(aws, mail, monkeypatch):
    messages = []
    monkeypatch.setattr(followups, "client", lambda name: type("Q", (), {"send_message": lambda self, **kw: messages.append(kw)})())
    owner = make_user()
    followups.design_done(make_design(owner))
    assert mail["ready"] == [] and messages[0]["DelaySeconds"] == 600 <= 900
    assert json.loads(messages[0]["MessageBody"]) == {"id": "d" * 32, "ready_email": True}
    mail["mode"] = "off"
    followups.design_done(make_design(owner))
    assert len(messages) == 1


def test_an_opened_design_gets_no_ready_email_but_starts_the_series(sent, mail):  # noqa: F811
    cookies = sign_in(sent)
    owner = email_id(EMAIL)
    table().update_item(Key={"pk": owner}, UpdateExpression="SET updates_opt_in = :t", ExpressionAttributeValues={":t": True})
    design_id = body_of(new_design(cookies))["id"]
    path = {"id": design_id}
    call(api, "GET /api/designs/{id}", cookies=cookies, path=path, query={"seen": "1"})   # still drawing: not opened yet
    done(design_id)
    call(api, "GET /api/designs/{id}", cookies=cookies, path=path)                        # a tab in the background
    design = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    assert "opened_at" not in design
    followups.design_done(design)
    assert call(api, "GET /api/designs/{id}", cookies=cookies, path=path, query={"seen": "1"})["statusCode"] == 200
    waited(design_id)
    assert mail["ready"] == [] and "Item" in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})


def test_at_most_one_ready_email_a_day(aws, mail):
    owner = make_user(updates=False, pass_until=now() + 30 * 86400)     # a Pass buyer: ten designs in a day
    ids = [f"{n:x}" * 32 for n in range(10)]
    for design_id in ids:
        finished(owner, design_id)
    waited(ids[0])                                                       # SQS can deliver twice
    assert len(mail["ready"]) == 1 and mail["ready"][0][1]["url"].endswith(ids[0]) and mail["ready"][0][1]["pass"] is True
    let_a_day_pass(owner)
    finished(owner, "a" * 32)
    assert len(mail["ready"]) == 2


def test_no_ready_email_for_a_deleted_design_or_after_a_change_of_mind(aws, mail):
    owner = make_user()
    followups.design_done(make_design(owner))
    table().delete_item(Key={"pk": "DESIGN#" + "d" * 32})
    waited("d" * 32)
    followups.design_done(make_design(owner))
    mail["mode"] = "off"
    waited("d" * 32)
    mail["mode"] = "ready"
    table().update_item(Key={"pk": owner}, UpdateExpression="SET followups_off = :t", ExpressionAttributeValues={":t": True})
    waited("d" * 32)
    assert mail["ready"] == []


def test_a_failed_send_does_not_use_up_the_day(aws, mail, monkeypatch):
    owner = make_user()

    def broken(*_):
        raise ClientError({"Error": {"Code": "Throttling"}}, "SendEmail")
    with monkeypatch.context() as m:
        m.setattr(emails, "design_ready", broken)
        assert finished(owner) == {"batchItemFailures": []}
    finished(owner, "e" * 32)
    assert len(mail["ready"]) == 1


def test_the_page_says_when_the_design_was_seen():
    js = (Path(__file__).resolve().parents[1] / "web" / "design.js").read_text()
    assert 'document.visibilityState === "visible"' in js and '(inView ? "?seen=1" : "")' in js
    assert "if (!inView) { seenWhenShown(id); }" in js


def test_guest_designs_get_no_email(aws, mail):
    finished("GUEST#" + "a" * 32)
    assert mail["ready"] == []


def test_series_stops_for_pass_buyers(aws, mail):
    owner = make_user(updates=True)
    followups.design_done(make_design(owner))
    table().update_item(Key={"pk": owner}, UpdateExpression="SET pass_until = :u",
                        ExpressionAttributeValues={":u": now() + 86400})
    table().update_item(Key={"pk": f"FOLLOWUP#{owner}"}, UpdateExpression="SET next_at = :t",
                        ExpressionAttributeValues={":t": 1})
    assert mailer.handler({}, None)["sent"] == 0 and mail["plan"] == []
    assert "Item" not in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})


def test_unsubscribe_link(sent, mail):  # noqa: F811
    owner = make_user(updates=True)
    finished(owner)
    url = mail["ready"][0][2]
    query = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
    assert guest_call("GET /api/unsubscribe", query={**query, "t": "wrong-token-123"})["headers"]["Location"] \
        == "/unsubscribed.html?status=invalid"
    response = guest_call("GET /api/unsubscribe", query=query)
    assert response["headers"]["Location"] == "/unsubscribed.html?status=ok"
    user = table().get_item(Key={"pk": owner})["Item"]
    assert user["followups_off"] is True and user["updates_opt_in"] is False
    assert "Item" not in table().get_item(Key={"pk": f"FOLLOWUP#{owner}"})
    let_a_day_pass(owner)
    finished(owner, "e" * 32)
    assert len(mail["ready"]) == 1  # no more design emails


def test_saving_with_updates_starts_the_series(sent, mail):  # noqa: F811
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    done(design_id)
    guest_call("POST /api/auth/start", {"email": EMAIL, "agree": True, "updates": True}, cookies=cookies)
    query = dict(p.split("=", 1) for p in sent["links"][-1][1].split("?", 1)[1].split("&"))
    guest_call("GET /api/auth/verify", query=query)
    item = table().get_item(Key={"pk": f"FOLLOWUP#{email_id(EMAIL)}"})["Item"]
    assert item["design"] == design_id


def test_email_templates_render(aws, monkeypatch):
    seen = []
    monkeypatch.setattr(emails, "send_simple", lambda to, subject, text, html, reply_to=None: seen.append((subject, text, html)))
    facts = {"url": "https://yardviz.com/design.html#d=x", "style": "California native", "area": "front yard",
             "low": 9000, "high": 18000, "rebate": 1050, "kept_until": "March 21, 2027"}
    emails.design_ready("a@example.com", facts, "https://yardviz.com/api/unsubscribe?id=x&t=y")
    emails.followup_plan("a@example.com", facts, "https://u", "PO Box 1, Elk Grove, CA")
    emails.followup_last("a@example.com", facts, "https://u", "PO Box 1, Elk Grove, CA", "February 28, 2027")
    assert [s for s, _, _ in seen] == ["Your YardViz design is ready", "From yard design to a plan you can build",
                                       "Your yard design: next steps"]
    assert all("3 free designs a day" in part for part in seen[0][1:])
    seen.clear()
    emails.design_ready("a@example.com", {**facts, "pass": True}, "https://u")
    assert not any("3 free designs" in part or "{more}" in part for part in seen[0][1:])


def test_every_design_email_has_a_way_out(aws, monkeypatch):
    seen = []
    monkeypatch.setattr(emails, "send_simple", lambda to, subject, text, html, reply_to=None: seen.append((subject, text, html)))
    facts = {"url": "https://yardviz.com/design.html#d=x", "style": "California native", "area": "front yard",
             "low": 9000, "high": 18000, "rebate": 1050, "kept_until": "March 21, 2027"}
    emails.design_ready("a@example.com", facts, "https://u")
    emails.followup_plan("a@example.com", facts, "https://u", "PO Box 1, Elk Grove, CA")
    emails.followup_last("a@example.com", facts, "https://u", "PO Box 1, Elk Grove, CA", "February 28, 2027")
    assert "Stop design emails" in seen[0][1] and "PO Box" not in seen[0][1]
    assert all("Unsubscribe" in t and "PO Box 1" in t and "PO Box 1" in h for _, t, h in seen[1:])
    assert "$1,050" in seen[1][1] and "February 28, 2027" in seen[2][2]
