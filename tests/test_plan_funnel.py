"""Project Pass extras and funnel counts (ADR-0016)."""
import json

import boto3
import pytest
from conftest import REGION, call
from test_admin import call_admin
from test_api import new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_sharing import _done

import ai
import api
import estimate
import passes
from common import email_id

SHOP = {"plants": [{"name": "Manzanita", "quantity": 7, "container": "5 gallon", "mature_width_ft": 4, "where": "front bed"},
                   {"name": "Not In Plan", "quantity": 3, "container": "1 gallon", "mature_width_ft": 2},
                   {"name": "manzanita", "quantity": "lots"}],
        "materials": [{"item": "Bark mulch, 3 inches", "quantity": 4.5, "unit": "cubic yards"}, {"item": "Bad", "quantity": -1}],
        "tips": ["Plant in fall."]}


@pytest.fixture
def model(sent, monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "ask_json", lambda images, system, q, **kw: calls.append(q) or SHOP)
    return calls


def _design(sent, lawn="replace_all"):
    cookies = sign_in(sent)
    design_id = json.loads(new_design(cookies, lawn=lawn)["body"])["id"]
    _done(design_id)
    return cookies, design_id


def test_plan_needs_the_pass_then_builds_once(sent, model):
    cookies, design_id = _design(sent)
    r = call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id})
    assert r["statusCode"] == 402 and json.loads(r["body"])["needsPass"] is True
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    r = call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id})
    body = json.loads(r["body"])
    assert r["statusCode"] == 200
    assert [p["name"] for p in body["shopping"]["plants"]] == ["Manzanita"]  # unknown plants and bad rows dropped
    assert body["shopping"]["materials"][0]["item"] == "Bark mulch, 3 inches" and len(body["shopping"]["materials"]) == 1
    assert "attachment" in body["download_after"] and "response-content-disposition" in body["download_after"].lower()
    reb = body["rebate"]
    assert reb["grass_sqft"] == int(body["prefs"]["sqft"] * 0.6) and reb["estimate"] == min(5000, int(reb["grass_sqft"] * 2.5))
    # ADR-0057: the list and the City's worksheet have the same number, from the size of the beds and not the model's 7.
    row, beds = body["shopping"]["plants"][0], body["shopping"]["bed_sqft"]
    assert row["quantity"] == reb["worksheet"][0]["quantity"] == round(0.7 * beds / (3.14159 * 4)) != 7
    call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id})
    assert len(model) == 1  # saved after the first time
    d = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert d["shopping_ready"] is True and d["estimate_parts"][0]["label"].startswith("Planting")


def test_cost_parts_cover_lawn_and_features():
    prefs = {"sqft": 1000, "change": "makeover", "style": "california_native", "lawn": "replace_part", "features": ["path_walkway"]}
    parts = estimate.parts(prefs)
    assert [p["label"].split(" (")[0] for p in parts] == ["Planting, mulch and materials", "Lawn removal", "Path or walkway"]
    assert estimate.grass_sqft(prefs) == 300


def test_funnel_counts_once_per_person_and_shows_in_admin(sent, model):
    cookies, design_id = _design(sent)
    for _ in range(3):
        assert call(api, "POST /api/event", {"name": "pass_offer_seen"}, cookies=cookies)["statusCode"] == 200
    assert call(api, "POST /api/event", {"name": "hack"}, cookies=cookies)["statusCode"] == 400
    status, s = call_admin("GET /api/admin/summary")
    f = s["funnel"]["7d"]
    assert f["signin_requested"] == 1 and f["signed_in"] == 1 and f["first_design"] == 1 and f["pass_offer_seen"] == 1
    assert [st["name"] for st in s["funnel"]["steps"]][:3] == ["guest_started", "guest_design", "signin_requested"]


def test_fit_budget_drops_costly_extras_first_then_lightens():
    prefs = {"sqft": 900, "change": "makeover", "style": "modern_low_maintenance", "lawn": "replace_all", "budget": "5k_15k",
             "features": ["patio_seating", "fire_pit", "path_walkway"]}
    assert estimate.compute(prefs)["over_budget"]
    new, changes, fits = estimate.fit_budget(prefs)
    assert fits and estimate.compute(new)["low"] <= 15000
    assert new["budget"] == "5k_15k" and new["sqft"] == 900 and new["style"] == prefs["style"]
    assert changes and all(isinstance(c, str) for c in changes)
    assert estimate.fit_budget({**prefs, "budget": "not_sure"}) is None  # no ceiling, nothing to fit


def test_budget_variant_endpoint(sent, model):
    cookies = sign_in(sent)
    design_id = json.loads(new_design(cookies, budget="under_5k", sqft=1200, change="makeover", features=["patio_seating"])["body"])["id"]
    _done(design_id)
    r = call(api, "POST /api/designs/{id}/variant", {"fitBudget": True}, cookies=cookies, path={"id": design_id})
    body = json.loads(r["body"])
    assert r["statusCode"] == 200 and body["changes"]
    item = boto3.resource("dynamodb", region_name=REGION).Table("yardviz").get_item(Key={"pk": f"DESIGN#{body['id']}"})["Item"]
    assert item["prefs"]["budget_fit"] is True and item["variant_of"] == design_id


def test_rebate_checks_follow_city_rules(sent, model):
    cookies, design_id = _design(sent)
    table = boto3.resource("dynamodb", region_name=REGION).Table("yardviz")
    table.update_item(Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET analysis.plants = :p",
                      ExpressionAttributeValues={":p": [{"name": "Manzanita", "water": "moderate"}]})
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    body = json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id})["body"])
    checks = {c["label"]: c for c in body["rebate"]["checks"]}
    assert checks["Only very low or low water plants"]["ok"] is False and "Manzanita" in checks["Only very low or low water plants"]["detail"]
    assert checks["At least 5 plants"]["ok"] is False  # moderate plants don't count
    assert body["rebate"]["worksheet"][0]["eligible"] is False and body["rebate"]["coverage_target"] == 60


def test_sample_plan_is_valid_and_passes_the_city_checks():
    import pathlib
    sample = json.loads((pathlib.Path(__file__).resolve().parents[1] / "web/examples/sample-plan.json").read_text())
    assert all(c["ok"] for c in sample["rebate"]["checks"])
    assert all(p["botanical_name"] for p in sample["shopping"]["plants"])
