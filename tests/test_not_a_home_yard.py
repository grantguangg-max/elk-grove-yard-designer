"""Photos that aren't home yards: ask first, draw once, say that it may not be accurate (ADR-0070)."""
import json

import boto3
import pytest
from conftest import GOOD_CHECK, PREFS, REGION, call
from test_api import new_design, sent, sign_in, upload_and_check  # noqa: F401  (sent is a fixture)
from test_worker import DESIGN_ID, GOOD_REVIEW, PLAN, design, item, run  # noqa: F401  (design is a fixture)

import ai
import api
import emails
import estimate
import homes
import photo_check
import plan
import worker
from common import email_id
from options import validate_prefs

OFFICE = {**GOOD_CHECK, "is_yard": False, "other_ground": True, "reason_if_not": "It shows an office entrance.",
          "summary": "The entrance of an office building with a lawn."}
ROUGH = {**validate_prefs(PREFS, ["Large oak tree"]), "not_home": True}


# ---------- the photo check ----------

def test_outdoor_ground_that_is_not_a_home_yard_gets_a_question():
    out = photo_check.decide(OFFICE)
    assert out["verdict"] == "ask" and out["not_home"] is True
    assert out["prefill"]["sqft_low"] == 500            # the form is filled in as for a yard


@pytest.mark.parametrize("change", [{"other_ground": False}, {"other_ground": None}, {"other_ground": "true"}])
def test_no_ground_to_plant_is_still_a_no(change):
    assert photo_check.decide({**OFFICE, **change})["verdict"] == "reject"


@pytest.mark.parametrize("fraction", [0.1, None])
def test_a_little_ground_is_still_a_no(fraction):
    out = photo_check.decide({k: v for k, v in {**OFFICE, "yard_fraction": fraction}.items() if v is not None})
    assert out["verdict"] == "reject" and "ground we could plant" in out["message"]


def test_a_home_yard_is_never_asked_about():
    out = photo_check.decide({**GOOD_CHECK, "other_ground": True})
    assert out["verdict"] == "ok" and "not_home" not in out


def test_the_question_leaves_room_for_people_in_the_photo():
    out = photo_check.decide({**OFFICE, "people_visible": True})
    assert out["verdict"] == "ask" and out["privacy"] == ["people"]


# ---------- the API ----------

def test_no_design_and_no_quota_without_a_yes(sent):
    sent["check"] = OFFICE
    cookies = sign_in(sent)
    before = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])["designs_left_today"]
    for anyway in ({}, {"anyway": False}, {"anyway": "yes"}):
        assert new_design(cookies, **anyway)["statusCode"] == 400
    after = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert after["designs_left_today"] == before and after["designs"] == []


def test_a_yes_makes_the_design_uses_one_and_is_remembered(sent):
    sent["check"] = OFFICE
    cookies = sign_in(sent)
    made = new_design(cookies, anyway=True)
    assert made["statusCode"] == 200
    d = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": json.loads(made["body"])["id"]})["body"])
    assert d["prefs"]["not_home"] is True and d["grass_sqft"] == 0 and d["area_id"] is None
    me = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert me["designs_left_today"] == 2
    assert "not_home" not in me["last_prefs"]           # the next photo may be their own yard


def test_a_yard_photo_cannot_be_marked_by_the_browser(sent):
    cookies = sign_in(sent)
    made = new_design(cookies, anyway=True, not_home=True)
    d = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": json.loads(made["body"])["id"]})["body"])
    assert "not_home" not in d["prefs"] and d["area_id"] == "front"


def test_a_saved_trial_design_stays_out_of_my_home(sent):
    sign_in(sent)
    user = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").get_item(Key={"pk": email_id_key()})["Item"]
    homes.adopt(user, [{"pk": "DESIGN#" + "b" * 32, "status": "done", "prefs": ROUGH}])
    user = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").get_item(Key={"pk": user["pk"]})["Item"]
    assert not (homes.get(user.get("home_id")) or {}).get("areas")


def email_id_key():
    from test_api import EMAIL
    scan = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").scan()["Items"]
    return next(i["pk"] for i in scan if email_id(EMAIL) in i["pk"] and i.get("email"))


# ---------- the drawing ----------

def _mark(design):
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET prefs.not_home = :t",
                                ExpressionAttributeValues={":t": True})


def test_drawn_once_even_when_the_check_fails_it(design):
    _mark(design)
    design["calls"]["review_answers"] = [{**GOOD_REVIEW, "house_preserved": False, "issues": "house changed"}]
    run()
    assert item(design)["status"] == "done" and len(design["calls"]["renders"]) == 1
    assert item(design)["quality"]["passed"] is False
    assert worker.NOT_HOME_RULE in design["calls"]["renders"][0]["instruction"]


def test_the_planner_does_not_refuse_what_was_already_answered(design, monkeypatch):
    _mark(design)
    asked = []

    def planner(images, system, question, **kw):
        if system == worker.PLAN_SYSTEM:
            asked.append(question)
            return {**PLAN, "is_yard": False}
        return dict(GOOD_REVIEW)
    monkeypatch.setattr(ai, "ask_json", planner)
    run()
    assert item(design)["status"] == "done"
    assert worker.NOT_HOME_PLAN in asked[0] and '"is_yard": true.' in asked[0]


def test_a_home_yard_is_drawn_and_planned_as_before(design):
    run()
    assert worker.NOT_HOME_RULE not in design["calls"]["renders"][0]["instruction"]
    assert worker.NOT_HOME_PLAN not in design["calls"]["plan"] and '"is_yard": false only if' in design["calls"]["plan"]


# ---------- what they are told afterwards ----------

def test_the_cost_is_marked_as_rough_and_the_rebate_left_out():
    cost = estimate.compute(ROUGH)
    assert cost["note"].startswith("A rough guess") and "not a bid" in cost["note"]
    assert cost["low"] == estimate.compute({**ROUGH, "not_home": False})["low"]
    done = {"prefs": ROUGH, "estimate": cost, "analysis": {"plants": [], "zones": []}}
    assert plan.rebate_status(done) is None
    assert plan.rebate(done, {"plants": []})["estimate"] == 0


def test_landscapers_are_told(monkeypatch):
    seen = []
    monkeypatch.setattr(emails, "send_with_attachments", lambda to, subject, text, html, *a, **k: seen.append(text + html))
    monkeypatch.setenv("SITE_URL", "https://yardviz.com")
    request = {"name": "A", "email": "a@example.com", "zip": "95814"}
    for prefs in (ROUGH, {**ROUGH, "not_home": False}):
        emails.quote_request("l@example.com", "", request, {"prefs": prefs, "estimate": {"low": 1, "high": 2}}, b"", b"", "a@example.com")
    assert seen[0].count("may not be accurate") == 2 and "may not be accurate" not in seen[1]
