"""Admin API: group check, summary, homeowner lookup, pass and share actions (ADR-0014)."""
import json

import boto3
from conftest import REGION
from test_api import new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_sharing import _done

import admin
import api
from common import email_id

ADMIN_CLAIMS = {"sub": "admin-sub-123456", "cognito:groups": "[admins]", "client_id": "abc"}


def call_admin(route, body=None, query=None, claims=ADMIN_CLAIMS):
    event = {"routeKey": route, "requestContext": {"authorizer": {"jwt": {"claims": claims}}}}
    if body is not None:
        event["body"] = json.dumps(body)
    if query:
        event["queryStringParameters"] = query
    response = admin.handler(event, None)
    return response["statusCode"], json.loads(response["body"])


def _homeowner_with_shared_design(sent, email="owner@example.com"):
    cookies = sign_in(sent, email)
    design_id = json.loads(new_design(cookies)["body"])["id"]
    _done(design_id)
    r = call(api_route="POST /api/designs/{id}/share", cookies=cookies, design_id=design_id)
    return cookies, design_id, json.loads(r["body"])["share"]["url"].rsplit("/", 1)[1]


def call(api_route, cookies, design_id):
    from conftest import call as c
    return c(api, api_route, {"confirm": True}, cookies=cookies, path={"id": design_id})


def test_non_admins_are_refused(sent):
    for claims in ({}, {"sub": "x", "cognito:groups": "[viewers]"}, {"sub": "x"}):
        status, body = call_admin("GET /api/admin/summary", claims=claims)
        assert status == 401


def test_summary_counts_today(sent):
    _homeowner_with_shared_design(sent)
    status, s = call_admin("GET /api/admin/summary")
    assert status == 200
    today = s["windows"]["today"]
    assert today["signups"] == 1 and today["designs"] == 1 and today["shares"] == 1
    assert s["today"]["designs_used"] == 1 and s["today"]["designs_cap"] == 20
    assert len(s["chart"]) == 14 and s["chart"][-1]["designs"] == 1
    assert s["recent"][0]["email"] == "owner@example.com" and s["recent"][0]["shared"] is True


def test_lookup_shows_designs_and_needs_a_real_email(sent):
    _homeowner_with_shared_design(sent)
    status, u = call_admin("GET /api/admin/user", query={"email": "Owner@Example.com "})
    assert status == 200 and u["email"] == "owner@example.com"
    assert u["designs"][0]["share"]["url"].startswith("https://yardviz.com/s/")
    assert "X-Amz-Signature" in u["designs"][0]["after_url"] and u["pass"]["active"] is False
    assert call_admin("GET /api/admin/user", query={"email": "nobody@example.com"})[0] == 400
    assert call_admin("GET /api/admin/user", query={"email": "not-an-email"})[0] == 400


def test_grant_extend_and_revoke_a_pass(sent):
    sign_in(sent)
    status, r = call_admin("POST /api/admin/pass", {"email": "owner@example.com", "action": "grant", "days": 30})
    assert status == 200 and r["label"]
    first = r["pass_until"]
    status, r = call_admin("POST /api/admin/pass", {"email": "owner@example.com", "action": "grant", "days": 5})
    assert r["pass_until"] == first + 5 * 86400
    user = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").get_item(
        Key={"pk": email_id("owner@example.com")})["Item"]
    assert int(user["pass_until"]) == r["pass_until"]
    assert call_admin("POST /api/admin/pass", {"email": "owner@example.com", "action": "revoke"})[0] == 200
    status, u = call_admin("GET /api/admin/user", query={"email": "owner@example.com"})
    assert u["pass"]["active"] is False
    assert call_admin("POST /api/admin/pass", {"email": "owner@example.com", "action": "grant", "days": 999})[0] == 400


def test_admin_can_turn_off_a_share(sent):
    _, _, share_id = _homeowner_with_shared_design(sent)
    assert call_admin("POST /api/admin/share/remove", {"shareId": share_id})[0] == 200
    from conftest import call as c
    assert c(api, "GET /s/{id}", path={"id": share_id})["statusCode"] == 410
    assert call_admin("POST /api/admin/share/remove", {"shareId": share_id})[0] == 400
