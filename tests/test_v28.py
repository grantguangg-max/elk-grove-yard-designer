"""v28 (ADR-0043): back yards get their own review questions, and the better of two equal drawings wins."""
import io

import pytest
from PIL import Image, ImageDraw

import compose
import options
import trees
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


def back(sqft=800, **more):
    return options.validate_prefs({"area": "back", "style": "california_native", "sqft": sqft, **more})


def plan_question(monkeypatch, prefs):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: asked.append(question) or {})
    worker.make_plan(b"", prefs, worker.estimate.compute(prefs), "")
    return asked[0]


def test_every_back_yard_has_a_reason_to_walk_out_without_unpriced_furniture(monkeypatch):
    question = plan_question(monkeypatch, back())
    assert options.BACK_REACH in question and "Add no furniture, patio or new path" in question
    assert options.BACK_SEAT_FAR not in question and options.BACK_SHADE not in question
    assert options.BACK_REACH not in plan_question(monkeypatch, options.validate_prefs({"area": "front", "style": "california_native", "sqft": 800}))


def test_a_second_place_to_sit_needs_room_and_a_request():
    assert options.BACK_SEAT_FAR in options.back_lines(back(800, features=["patio_seating"]))
    small = options.back_lines(back(200, features=["patio_seating"]))
    assert options.BACK_SEAT_NEAR in small and options.BACK_SEAT_FAR not in small
    fire = options.back_lines(back(800, features=["fire_pit"]))
    assert options.BACK_FIRE in fire and options.BACK_SHADE in fire and not any("Add no furniture" in x for x in fire)
    assert options.back_lines(options.validate_prefs({"area": "left", "style": "california_native", "sqft": 200})) == []


def test_play_stays_in_view_of_the_house():
    assert options.BACK_PLAY in options.back_lines(back(uses=["kids_play"])) and options.BACK_PLAY not in options.back_lines(back())


def test_a_photo_taken_from_the_back_door_gets_no_house(monkeypatch):
    out = worker.gemini_instruction(back(), {"photo_view": "from_house"})
    assert options.BACK_VIEWS["from_house"] in out and "the garage and its door" not in out and "the fences, gates and walls" in out
    assert "toward the back of the house" not in out
    assert options.BACK_VIEWS["to_house"] in worker.gemini_instruction(back(), {"photo_view": "to_house"})
    assert not any(v in worker.gemini_instruction(back(), {}) for v in options.BACK_VIEWS.values())
    assert '"house_seen"' in plan_question(monkeypatch, back())
    assert '"house_seen"' not in plan_question(monkeypatch, options.validate_prefs({"area": "front", "style": "california_native", "sqft": 800}))


@pytest.mark.parametrize("plan, view", [
    # What the planner wrote about the two test yards, when it had called both "from the house".
    ({"preserve": ["Tan stucco house with brown tile roof, two sets of sliding glass doors", "Wood fence on the left"]}, "to_house"),
    ({"house_seen": "tan stucco wall with a sliding door", "preserve": []}, "to_house"),
    ({"house_seen": "", "preserve": ["Wood fence at the back", "The neighbor's two-story house behind the fence", "Concrete patio by the house"]}, "from_house"),
    ({"preserve": ["Wood fence at the back"]}, ""),
])
def test_which_way_the_photo_looks_comes_from_what_is_in_it(plan, view):
    assert worker.photo_view(plan) == view


def test_an_unmeasured_drawing_does_not_beat_a_clean_one():
    unmeasured, clean = worker.measured(GOOD, {}, []), worker.measured(GOOD, {"walk_lost": 0.0, "old_ground": 0.07}, [])
    dirt = {**GOOD, "left_undone": 0.64}
    assert worker.score(clean) > worker.score(unmeasured) > worker.score(dirt)


def test_plants_are_not_added_objects():
    assert options.truly_added(["ornamental grasses and shrubs throughout beds", "flowering perennials"], back()) == []
    assert options.truly_added(["wooden bench throughout beds"], back())


def test_a_patchy_lawn_is_not_kept_exactly_as_it_is():
    for line in ("Healthy lawn with some bare patches, mowed short", "Healthy green lawn covering most of the yard with some scattered bare patches"):
        assert worker.OLD_GROUND.search(line)
    for line in ("Concrete patio in front of the doors", "Ornamental grass clump by the fence, dry", "Wood fence behind the lawn"):
        assert not worker.OLD_GROUND.search(line)


def test_low_plants_around_a_small_shrub_that_stays():
    yard = {"plants": [{"label": "small shrub by the left fence"}]}
    assert "at least 4 feet past it" in worker.yard_block(yard, front=False)
    assert "at least 4 feet past it" not in worker.yard_block(yard, front=True)


def test_far_seating_does_not_touch_the_patio():
    assert "the two never touch" in options.BACK_SEAT_FAR and "the two never touch" not in options.BACK_SEAT_NEAR


def test_a_patio_outside_the_back_door_is_not_a_house_in_view():
    kept = ["Concrete patio directly outside the back door, full width of visible area", "Wood fence along the back"]
    assert worker.photo_view({"house_seen": "", "preserve": kept}) == "from_house"
    assert worker.photo_view({"house_seen": "", "preserve": ["Tan stucco house with a sliding door", *kept]}) == "to_house"


def test_a_walk_from_the_sidewalk_needs_no_new_one():
    import photo_check
    from conftest import GOOD_CHECK as CHECK
    for reaches, expected in ((True, "good"), (False, "narrow"), (None, "narrow")):
        assert photo_check.decide({**CHECK, "entry_walk": "narrow", "walk_from_sidewalk": reaches})["prefill"]["entry_walk"] == expected
    front = {"area": "front", "features": ["path_walkway"]}
    there = worker.settled(front, {"walk_ends_early": False})
    assert "no second walk beside it" in options.walkway_line(there)
    for yard_ in ({"walk_ends_early": True}, {"walk_ends_early": None}, None):
        assert "from the sidewalk to the porch steps" in options.walkway_line(worker.settled(front, yard_))


def test_a_replaced_front_walk_fails_and_is_put_back():
    front = {"area": "front", "features": ["path_walkway"], "keep": [], "labels": {"style": "Modern", "area": "Front yard"}}
    r = worker.with_look(GOOD, {"old_walk": "changed"}, front)
    assert not worker.passed(r) and worker.can_touch_up(r)
    assert "Put it back as in the second image" in worker.touch_up_instruction(r, front)
    for fine in ("same", "none", None):
        assert worker.passed(worker.with_look(GOOD, {"old_walk": fine}, front))


def test_outlines_that_run_into_the_next_lot_do_not_count(monkeypatch):
    import area
    monkeypatch.setattr(area, "ground_sqft", lambda *a: 1240)
    assert area.sqft_range([], 1, 1) == (930, 1550) and area.sqft_range([], 1, 1, check=(420, 570)) == (420, 570)
    assert area.sqft_range([{"kind": "next_ground"}], 1, 1, check=(420, 570)) == (930, 1550)      # v28.3: cut at the lot line
    assert area.sqft_range([], 1, 1, check=(900, 1100)) == (930, 1550) == area.sqft_range([], 1, 1, check=(None, None))


def test_nothing_new_by_the_trunk_of_an_oak():
    assert "within 10 feet of its trunk" in worker.yard_block({"plants": [{"label": "large oak tree"}]}, front=False)
    assert "trunk, no planting" not in worker.yard_block({"plants": [{"label": "small shrub"}]}, front=False)


def test_the_brief_leaves_a_ring_around_an_oak():
    assert "That empty ring" in worker.gemini_instruction(back(), {}, plants={"keep": ["Large oak tree"]})
    assert "That empty ring" not in worker.gemini_instruction(back(), {}, plants={"keep": ["small shrub"]})


def test_a_new_walk_lines_up_with_the_front_door():
    assert "centered on the front door" in options.walkway_line({"area": "front", "features": ["path_walkway"]})


def test_the_yard_next_door_is_off_limits(monkeypatch):
    front = {**back(), "area": "front", "features": []}
    front["labels"] = {**front["labels"], "area": "Front yard"}
    assert options.NEIGHBOR_RULE in worker.gemini_instruction(front, {}) and options.NEIGHBOR_RULE in plan_question(monkeypatch, front)
    assert options.NEIGHBOR_RULE not in worker.gemini_instruction(back(), {})
    r = worker.with_look({**GOOD, "outside_preserved": True}, {"next_door": "changed"}, front)
    assert not worker.passed(r) and worker.can_touch_up(r) and "exactly as in the second image" in worker.touch_up_instruction(r, front)
    assert worker.passed(worker.with_look(GOOD, {"next_door": "same"}, front))


def test_no_new_tree_past_the_driveway_away_from_the_door():
    def box(a, b):
        return [(a, 400), (b, 400), (b, 500), (a, 500)]
    yard = {"areas": [box(20, 400), box(680, 990)], "plants": [{"points": box(300, 330)}], "garage": [box(420, 640)], "door": [box(203, 243)]}
    assert trees.room(yard) and max(y for _, y in trees.room(yard)) <= 640
    assert any(x >= 640 for x, _ in trees.room({**yard, "door": []}))   # which side is the neighbor's isn't known
