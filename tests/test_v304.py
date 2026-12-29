"""v30.4 (ADR-0066): on the plan, the ballpark cost follows the beds the homeowner measured."""
import json

import pytest

import api
import estimate
import passes
import plan
from conftest import call
from test_api import sent  # noqa: F401  (a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401
from test_v297 import WEB

PREFS = {"sqft": 1000, "style": "modern_low_maintenance", "lawn": "replace_all", "change": "makeover", "features": [], "budget": "not_sure", "area": "front"}


def _sum(parts, key):
    return sum(p[key] for p in parts)


@pytest.mark.parametrize("lawn", ["replace_all", "replace_part", "keep", "no_lawn"])
@pytest.mark.parametrize("change", ["makeover", "balanced", "refresh"])
@pytest.mark.parametrize("beds", [40, 300, 632, 2500])
def test_the_price_is_the_measured_beds_times_the_same_rates(lawn, change, beds):
    prefs = {**PREFS, "lawn": lawn, "change": change, "features": ["patio_seating", "lighting"]}
    saved = estimate.compute(prefs)
    got = estimate.measured(prefs, beds, saved)
    low, high = estimate.STYLE_RATES[prefs["style"]]
    grass = estimate.grass_sqft(estimate.measured_prefs(prefs, beds))
    assert grass <= beds
    assert got["low"] == pytest.approx(max(3000, beds * low + 4000 + grass * 1.5), abs=260)
    assert got["high"] == pytest.approx(max(5000, beds * high + 12000 + grass * 3.5), abs=260)
    assert (got["photo_low"], got["photo_high"]) == (saved["low"], saved["high"])
    parts = estimate.parts(estimate.measured_prefs(prefs, beds), got)
    assert _sum(parts, "low") == pytest.approx(got["low"], abs=1000) and _sum(parts, "high") == pytest.approx(got["high"], abs=1000)
    assert f"{beds:,} sq ft of beds" in parts[0]["label"]


def test_a_full_makeover_measured_as_the_photo_had_it_costs_the_same():
    saved = estimate.compute(PREFS)
    got = estimate.measured(PREFS, 1000, saved)
    assert (got["low"], got["high"]) == (saved["low"], saved["high"])


def test_the_wall_and_missing_features_stay_what_the_design_had():
    small = {**PREFS, "sqft": 200, "features": ["seat_walls", "fountain"]}
    saved = estimate.without(small, ["fountain"])
    got = estimate.measured(small, 900, saved)
    parts = estimate.parts(estimate.measured_prefs(small, 900), got)
    assert got["small_wall"] and got["features_out"] == ["fountain"]
    assert [(p["low"], p["high"]) for p in parts if "wall" in p["label"].lower()] == [estimate.SMALL_WALL] and not any("ountain" in p["label"] for p in parts)
    large = {**small, "sqft": 900}
    assert not estimate.measured(large, 150, estimate.compute(large)).get("small_wall")


def test_the_plan_page_price_list_and_rebate_use_one_bed_size(sent, model):
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    ask = lambda query: json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query=query)["body"])
    photo, tape = ask(None), ask({"beds": "900"})
    assert not photo["estimate"].get("measured") and tape["estimate"]["measured"]
    assert tape["estimate"]["planted_sqft"] == tape["shopping"]["bed_sqft"]
    assert (tape["estimate"]["photo_low"], tape["estimate"]["photo_high"]) == (photo["estimate"]["low"], photo["estimate"]["high"])
    assert tape["prefs"] == photo["prefs"]
    line = next((p["label"] for p in tape["estimate_parts"] if "Lawn removal" in p["label"]), None)
    assert line is None or f"{tape['rebate']['grass_sqft']:,} sq ft" in line
    assert ask(None)["estimate"] == photo["estimate"]             # nothing is saved


def test_the_page_says_what_the_price_follows():
    js = (WEB / "plan.js").read_text()
    assert "This follows the beds you measured. From the photo alone it was " in js and "Planning estimate only, not a bid" in estimate.compute(PREFS)["note"]
