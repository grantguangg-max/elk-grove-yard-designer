"""v29.6 (ADR-0063): walls and a fountain that fit a small yard."""
import pytest

import estimate
import options
import quantities
import worker
from test_v282 import why_not

BASE = {"area": "front", "style": "california_native", "budget": "under_5k", "features": ["seat_walls", "fountain"]}


def choices(sqft, **more):
    return options.validate_prefs({**BASE, "sqft": sqft, **more})


@pytest.mark.parametrize("sqft,small", [(160, True), (299, True), (300, False), (900, False)])
def test_a_small_yard_gets_one_short_wall_and_a_small_fountain(sqft, small):
    prefs = choices(sqft)
    brief, plan = worker.gemini_instruction(prefs, {}), " ".join(options.feature_sizes(prefs))
    for text in (brief, plan):
        assert ("8 feet long" in text and "2 feet high" in text) == small and ("12 feet long" in text and "3 to 4 feet high" in text) != small
    zones = options.with_feature_zones({"zones": []}, prefs)["zones"]
    assert len(zones) == 2 and ("about 8 feet" in zones[0]["design"]) == small
    assert ("8 feet long" in worker.feature_prompts(["seat_walls"], prefs)) == small


def wall(parts):
    return next((p["low"], p["high"]) for p in parts if p["label"] == "Stone seat walls")


def test_the_price_follows_and_old_designs_still_add_up():
    prefs = choices(160)
    new = estimate.compute(prefs)
    assert new["small_wall"] and wall(estimate.parts(prefs)) == wall(estimate.parts(prefs, new)) == (700, 2000)
    old = {k: v for k, v in new.items() if k != "small_wall"}
    assert wall(estimate.parts(prefs, old)) == (2000, 6000) == wall(estimate.parts(choices(600), estimate.compute(choices(600))))
    assert "small_wall" not in estimate.compute(choices(160, features=["fountain"]))


def test_the_free_example_in_a_small_yard_is_a_plant_with_a_few_of_it():
    def shown(names, sqft):
        return quantities.preview([{"name": n} for n in names], {**choices(sqft, features=[]), "lawn": "replace_all"})
    small = shown(["Cleveland sage", "Common yarrow"], 60)
    assert small["name"] == "Common yarrow" and small["quantity"] >= 3
    assert shown(["Cleveland sage", "Common yarrow"], 900)["name"] == "Cleveland sage"
    assert shown(["Cleveland sage"], 60)["quantity"] < 3


@pytest.mark.parametrize("sqft", [60, 160, 250, 600, 1500])
def test_the_parts_reach_the_least_a_job_costs(sqft):
    prefs = choices(sqft)
    total, parts = estimate.compute(prefs), estimate.parts(prefs)
    for k in ("low", "high"):
        assert abs(sum(p[k] for p in parts) - total[k]) <= 500 * len(parts)
        assert sum(p[k] for p in parts) >= dict(low=3000, high=5000)[k]
    assert all(p["low"] <= p["high"] for p in parts)


def test_a_small_front_yard_is_not_offered_a_wall_or_a_fountain():
    small, big = {"prefill": {"sqft_high": 200}}, {"prefill": {"sqft_high": 500}}
    cases = [("fountain", "front", small, None), ("seat_walls", "front", small, None), ("fountain", "back", small, None), ("fountain", "front", big, None),
             ("fountain", "front", {}, None), ("fountain", "front", small, None, True), ("fountain", "front", small, {"features": ["fountain"], "sqft": 200}),
             ("fountain", "front", small, {"features": ["fountain"], "sqft": 420}), ("fountain", "front", small, {"features": ["fountain"], "sqft": 420}, True)]
    assert why_not(cases) == ["photo", "photo", "", "", "", "", "", "photo", ""]
