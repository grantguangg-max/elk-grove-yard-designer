"""v29 (ADR-0055): stone seat walls and a fountain can be asked for."""
import json
import re
from pathlib import Path

import pytest

import estimate
import options
import worker
from test_v25 import GOOD

ROOT = Path(__file__).resolve().parents[1]
BOTH = ["seat_walls", "fountain"]


def wants(features, **more):
    return {"area": "front", "features": features, "keep": [], "labels": {"style": "Modern", "area": "Front yard"}, **more}


@pytest.mark.parametrize("text,features,taken", [
    ("A stone fountain by the walk.", [], True), ("A stone fountain by the walk.", ["fountain"], False), ("A stone fountain by the walk.", ["seat_walls"], True),
    ("A low seat wall.", [], True), ("A low seat wall.", ["seat_walls"], False), ("A low seat wall.", ["patio_seating"], False),
    ("A birdbath.", BOTH, True), ("A wooden bench.", BOTH, True)])
def test_only_what_was_asked_for_stays_in_the_plan(text, features, taken):
    assert options.mentions_unasked(text, wants(features)) is taken


def test_the_brief_does_not_forbid_what_was_asked_for():
    assert "walls" in options.nothing_else(wants([])) and "walls" not in options.nothing_else(wants(["seat_walls"]))
    assert options.truly_added(["low stone wall along the walk", "stone fountain", "birdbath"], wants(BOTH)) == ["birdbath"]
    assert options.truly_added(["low stone wall along the walk", "stone fountain"], wants([])) == ["low stone wall along the walk", "stone fountain"]


def test_a_picture_without_them_is_drawn_again_and_not_priced():
    seen = {"things": {"low stone wall": "along the walk", "fountain, or a rock or bowl with running water": ""}}
    r = worker.with_look(GOOD, seen, wants(BOTH))
    assert r["features_missing"] == ["fountain"] and not worker.passed(r)
    prefs = {"area": "front", "sqft": 470, "style": "modern_low_maintenance", "budget": "over_30k", "change": "makeover", "lawn": "replace_all", "features": BOTH}
    full, less = estimate.compute(prefs), estimate.without(prefs, ["fountain"])
    assert (full["low"] - less["low"], full["high"] - less["high"]) == estimate.FEATURE_ADDERS["fountain"]


def test_the_form_the_prices_and_the_sample_yard_agree():
    form, js = (ROOT / "web/design.html").read_text(), (ROOT / "web/design.js").read_text()
    prices = dict(re.findall(r"(\w+): (\d+)", js[js.index("var FEATURE_FROM"):js.index("var BUDGET_TOP")]))
    assert {f: str(low) for f, (low, _high) in estimate.FEATURE_ADDERS.items()} == prices
    for f in options.FEATURES:
        assert f'name="features" value="{f}"' in form
    assert "won't include stone walls" not in json.dumps(json.loads((ROOT / "web/examples/demo.json").read_text()))


def test_what_is_priced_has_a_place_in_the_plan():
    said = {"zones": [{"where": "center", "design": "Agaves in gravel around a low tiered fountain."}]}
    zones = options.with_feature_zones(said, wants(BOTH))["zones"]
    assert [z["where"] for z in zones] == ["center", "Stone seat walls"]
    assert options.with_feature_zones(said, wants([]))["zones"] == said["zones"]


def test_a_second_fountain_is_not_added():
    text = worker.touch_up_instruction(worker.with_look(GOOD, {"things": {"fountain, or a rock or bowl with running water": ""}}, wants(BOTH)), wants(BOTH))
    assert "add no second" in text


NOT_SEEN = {"things": {"low stone wall": "", "fountain, or a rock or bowl with running water": ""}}


@pytest.mark.parametrize("named,missing", [
    (["low stone wall by the driveway", "stone water feature near the door"], []), (["stone fountain in the left bed"], ["seat_walls"]),
    (["no fountain visible", "missing stone wall"], BOTH), (["planter urn by door", "stone wall of the house"], BOTH),
    (["bubbling rock near the door", "low stone seat wall"], []),
    ([], BOTH), (["bench by the fountain", "pot on the stone wall"], BOTH)])
def test_left_out_only_when_neither_question_saw_it(named, missing):
    r = worker.settle_objects({**GOOD, "added_objects": named}, wants(BOTH))
    assert (worker.with_look(r, NOT_SEEN, wants(BOTH)).get("features_missing") or []) == missing


def test_scattered_boulders_are_landscaping():
    assert options.truly_added(["decorative boulders scattered", "decorative boulders multiple locations"], wants([])) == []
    assert options.truly_added(["lanterns scattered in the bed"], wants([])) == ["lanterns scattered in the bed"]


def test_the_planner_gets_the_sizes_that_are_priced():
    assert [x.split(",")[0] for x in options.feature_sizes(wants(BOTH))] == ["Stone seat walls", "Fountain"] and options.feature_sizes(wants([])) == []
