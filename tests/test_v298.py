"""v29.6 (ADR-0063): walls and a fountain that fit a small yard."""
import pytest

import estimate
import options
import worker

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
