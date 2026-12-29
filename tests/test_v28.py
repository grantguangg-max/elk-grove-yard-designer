"""v28 (ADR-0043): back yards get their own review questions, and the better of two equal drawings wins."""
import io

import pytest
from PIL import Image, ImageDraw

import compose
import options
import worker

FIT = {"dx": 0, "dy": 0, "scale": 1.0, "agreement": 1.0}
PATIO = [[300, 600], [700, 600], [700, 800], [300, 800]]
GOOD = {"house_preserved": True, "realistic": True, "style_match": 5}


def yard():
    image = Image.effect_noise((800, 600), 30).convert("RGB")
    ImageDraw.Draw(image).rectangle((240, 360, 560, 480), fill=(150, 146, 140))
    return image


def lost(change):
    image = yard()
    base = image.copy()
    change(ImageDraw.Draw(image))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=95)
    return compose.fidelity(base, buffer.getvalue(), None, FIT, street=False, walks=[PATIO])["walk_lost"]


def test_sun_and_shade_on_a_patio_do_not_cover_it():
    assert lost(lambda d: d.rectangle((240, 360, 400, 480), fill=(225, 222, 216))) < 0.05
    assert lost(lambda d: d.rectangle((240, 360, 400, 480), fill=(92, 92, 98))) < 0.05


def test_plants_on_a_patio_still_count():
    assert lost(lambda d: d.rectangle((240, 360, 400, 480), fill=(70, 110, 50))) > 0.3
    assert lost(lambda d: d.rectangle((240, 360, 400, 480), fill=(150, 110, 190))) > 0.3


def test_equal_points_go_to_the_drawing_with_less_left_undone():
    first = worker.measured(GOOD, {"walk_lost": 0.36}, [])
    third = worker.measured(GOOD, {"walk_lost": 0.16}, [])
    assert worker.points(first) == worker.points(third) and worker.score(third) > worker.score(first)
    assert worker.score(worker.measured(GOOD, {"old_ground": 0.38}, [])) > worker.score(worker.measured(GOOD, {"old_ground": 0.62}, []))
    assert worker.score(first) > worker.score(None)


@pytest.mark.parametrize("area, driveway", [("front", True), ("back", False), ("left", False)])
def test_the_reviewer_is_asked_about_what_this_yard_has(monkeypatch, area, driveway):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: asked.append(question) or dict(GOOD))
    worker.review(b"", b"", options.validate_prefs({"area": area, "style": "california_native", "sqft": 400}))
    assert ("driveway shape and edges" in asked[0]) is driveway
    assert ("there is no front door or driveway to judge" in asked[0]) is not driveway
    assert asked[0].count('"entry_clear"') == 1 and '"outside_preserved"' in asked[0]


def test_backyard_rules_reach_the_brief():
    prefs = options.validate_prefs({"area": "back", "style": "california_native", "sqft": 400, "lawn": "replace_part"})
    brief = worker.gemini_instruction(prefs, {})
    assert "under 12 inches tall" in brief and "not mirror images" in brief and "open to walk through" in brief
    assert "without brown, bare or patchy spots" in brief
