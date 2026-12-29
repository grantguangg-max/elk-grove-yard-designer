"""v27 (ADR-0034): must-pass rules before points, at most three drawings, and a fresh start for the third."""
import json

import pytest
from test_v25 import FIT, GOOD, YARD  # noqa: F401
from test_v26 import BUSH, SEEN, garage_scene, planted, prefs

import align
import gemini
import worker
import compose
from PIL import Image, ImageDraw
from test_paving import _noise, jpeg

ALL_MUST = {"features_missing": ["fire_pit"], "scene_moved": True, "house_preserved": False, "garage_preserved": False, "kept_items_present": False, "hidden_revealed": True,
            "path_missing": True, "walk_replaced": True, "walk_buried": True, "emptied": True, "next_door_changed": True, "wrong_path": "tan granite", "lawn_missing": True, "built_missing": ["raised bed"]}
ALL_POINTS = {"entry_clear": False, "paving_preserved": False, "realistic": False, "added_objects": True, "outside_preserved": False,
              "ground_finished": False, "new_paving": True}


def test_the_points_add_up_to_a_hundred():
    assert sum(worker.POINTS.values()) + worker.STYLE_POINTS == 100
    assert worker.points({**GOOD, "style_match": 5}) == 100
    assert set(ALL_MUST) == set(worker.MUST) and set(ALL_POINTS) == set(worker.POINTS)


@pytest.mark.parametrize("key,value", [*ALL_MUST.items(), *ALL_POINTS.items(), ("style_match", 2)])
def test_one_thing_wrong_is_never_a_pass(key, value):
    bad = {**GOOD, "style_match": 5, key: value}
    assert not worker.passed(bad) and worker.failed_checks(bad) == [key]
    assert worker.passed({**GOOD, "style_match": 3})


@pytest.mark.parametrize("key,value", ALL_MUST.items())
def test_a_pretty_picture_that_breaks_a_must_pass_rule_never_wins(key, value):
    plain = {**GOOD, **ALL_POINTS, "style_match": 1}
    assert worker.score(plain) > worker.score({**GOOD, "style_match": 5, key: value})


def drawings(monkeypatch, reviews, edit=None, seconds=0):
    """Runs the drawing loop with these reviews. Returns the briefs, the pictures each one started from, and the result."""
    base, sent, sources, answers, clock = garage_scene(), [], [], list(reviews), [0]

    def draw(photo, text, **k):
        sent.append(text)
        sources.append(photo)
        clock[0] += seconds
        return jpeg(planted(base)), "image/jpeg"
    monkeypatch.setattr(gemini, "edit_image", draw)
    monkeypatch.setattr(worker, "review", lambda *a, **k: json.loads(json.dumps(answers.pop(0))))
    monkeypatch.setattr(worker.time, "monotonic", lambda: clock[0])
    photo = align.to_jpeg(base)
    _image, quality = worker.render_with_review(photo, prefs(), SEEN, base=base, plants={"keep": [BUSH["label"]]}, edit=edit)
    return sent, [s == photo for s in sources], quality


def test_the_first_good_picture_ends_it(monkeypatch):
    sent, _from, quality = drawings(monkeypatch, [GOOD])
    assert len(sent) == 1 and quality["passed"] and "tries" not in quality


def test_the_third_drawing_starts_over_and_names_every_problem(monkeypatch):
    blocked, moved_bush = {**GOOD, "entry_clear": False}, {**GOOD, "kept_items_present": False, "gone": [BUSH["label"]]}
    sent, from_photo, quality = drawings(monkeypatch, [blocked, moved_bush, GOOD])
    assert from_photo == [True, False, True]                      # drawn, touched up, started over
    assert "front door" in sent[2] and "replaced plants that stay: " + BUSH["label"] in sent[2]
    assert quality["passed"] and quality["renders"] == 3 and [len(t["failed"]) for t in quality["tries"]] == [1, 1, 0]


def test_when_all_three_fail_the_one_with_the_fewest_broken_rules_is_shown_with_a_note(monkeypatch):
    house, objects = {**GOOD, "house_preserved": False}, {**GOOD, "added_objects": True, "style_match": 1}
    sent, _from, quality = drawings(monkeypatch, [house, objects, house])
    assert len(sent) == 3 and not quality["passed"] and quality["failed"] == ["added_objects", "style_match"]
    assert quality["note"] == "Something that isn't part of the garden may have been added."


def test_no_third_drawing_when_time_runs_out(monkeypatch):
    bad = {**GOOD, "house_preserved": False}
    assert len(drawings(monkeypatch, [bad] * 3, seconds=70)[0]) == 2
    assert len(drawings(monkeypatch, [bad] * 3, seconds=30)[0]) == 3


def test_changing_plants_still_takes_two_at_most(monkeypatch):
    base = garage_scene()
    edit = {"source": align.to_jpeg(base), "image": base, "instruction": lambda emphasis: "swap " + emphasis}
    assert len(drawings(monkeypatch, [{**GOOD, "house_preserved": False}] * 3, edit=edit)[0]) == 2


# ---------- the open question: what the scores missed in the saved stucco drawings ----------

LABEL = BUSH["label"]
WALK = prefs(features=["path_walkway"])


def test_the_open_question_never_says_what_was_asked_for(monkeypatch):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: (asked.append(question), {"new_paths": []})[1])
    assert worker.look(b"a", b"b", WALK, {"keep": [LABEL]}) == {"new_paths": []}
    assert LABEL in asked[0] and "granite" not in asked[0] and "asked" not in asked[0]
    worker.look(b"a", b"b", prefs(built=["wooden raised bed by the fence"]), {})     # also without plants or a path to look for
    assert "wooden raised bed by the fence" in asked[1] and '"plants"' not in asked[1]


def test_a_failed_open_question_leaves_the_review_alone(monkeypatch):
    def broken(*a, **k):
        raise ValueError("cut off")
    monkeypatch.setattr(worker.ai, "ask_json", broken)
    assert worker.look(b"a", b"b", WALK, {}) == {} and worker.with_look(GOOD, {}, WALK) == GOOD


@pytest.mark.parametrize("paths,ok", [
    (["tan decomposed granite, from the sidewalk to the porch steps"], True), (["Tan gravel path across the lawn to the door"], True),
    ([], False), (["dry creek of gray river rock from the lawn to the driveway"], False), (["mulched bed beside the lawn"], False)])
def test_a_missing_path_is_seen(paths, ok):
    r = worker.measured(worker.with_look(GOOD, {"new_paths": paths}, WALK), {}, [])
    assert worker.passed(r) is ok and worker.broken_rules(r) == ([] if ok else ["path_missing"])
    assert worker.passed(worker.measured(worker.with_look(GOOD, {"new_paths": paths}, prefs()), {}, []))     # none was asked for


def test_a_partly_replaced_bush_needs_both_the_eye_and_the_measurement():
    seen, facts = {"plants": {LABEL: "replaced"}}, {"part_changed": [LABEL]}
    r = worker.measured(worker.with_look(GOOD, seen, prefs()), facts, [])
    assert worker.broken_rules(r) == ["kept_items_present"] and r["altered"] == [LABEL] and worker.can_touch_up(r)
    assert LABEL in worker.touch_up_instruction(r, prefs()) and "Draw them whole" in worker.retry_emphasis(r, prefs())
    assert worker.passed(worker.measured(worker.with_look(GOOD, seen, prefs()), {}, []))
    assert worker.passed(worker.measured(worker.with_look(GOOD, {"plants": {LABEL: "same"}}, prefs()), facts, []))
    assert worker.passed(worker.measured(worker.with_look(GOOD, {"plants": {LABEL: "partly replaced"}}, prefs()), facts, []))
    gone = worker.measured(GOOD, {"gone": [LABEL]}, [])
    assert worker.score(GOOD) > worker.score(r) > worker.score(gone)


def test_a_changed_lower_half_is_measured():
    base = garage_scene()

    def part(top, bottom):
        out = planted(base)
        _noise(ImageDraw.Draw(out), (400, top, 500, bottom), (150, 190, 90), 34, 37, step=6)
        return compose.fidelity(base, jpeg(out), YARD, FIT, kept=[BUSH])["part_changed"]
    assert part(254, 298) == [LABEL] and part(288, 298) == [] and part(212, 236) == []


def test_the_flat_stone_over_a_planned_dry_creek_is_not_an_object():
    creek = {"picture": "A dry creek of river rock, crossed by a flat stone slab.", "zones": []}
    assert worker.truly_added(["small wooden bridge or culvert", "wooden bench"], prefs(), creek) == ["wooden bench"]
    assert worker.truly_added(["small wooden bridge"], prefs(), {}) == ["small wooden bridge"]


def test_a_close_look_decides_about_a_plant_that_may_have_changed(monkeypatch):
    base, answers, sizes = garage_scene(), [], []

    def ask(images, system, question, **k):
        sizes.append([len(i) for i in images])
        return answers.pop(0)
    monkeypatch.setattr(worker.ai, "ask_json", ask)
    photo, picture = align.to_jpeg(base), jpeg(planted(base))

    def judged(verdict):
        answers[:] = [dict(GOOD), {"plants": {LABEL: "replaced"}}, verdict]
        return worker.judge(photo, picture, prefs(), {}, {"keep": [LABEL]}, {"plants": [BUSH]}, {"part_changed": [LABEL]})
    assert worker.passed(judged({"verdict": "same"}))
    assert judged({"verdict": "Replaced"})["altered"] == [LABEL]
    assert sizes[2][0] < sizes[0][0] / 2                                     # only that corner of the photo
    answers[:] = [dict(GOOD), {"plants": {LABEL: "replaced"}}]
    assert worker.passed(worker.judge(photo, picture, prefs(), {}, {"keep": [LABEL]}, {"plants": [BUSH]}, {})) and not answers


def test_a_lawn_in_the_shade_counts_when_it_is_seen():
    facts = {"lawn_stays": True, "lawn": 0.0}
    part = prefs(lawn="replace_part")
    assert worker.broken_rules(worker.measured(worker.with_look(GOOD, {"lawn": False}, part), facts, [])) == ["lawn_missing"]
    assert worker.broken_rules(worker.measured(GOOD, facts, [])) == ["lawn_missing"]
    assert worker.passed(worker.measured(worker.with_look(GOOD, {"lawn": True}, part), facts, []))


# ---------- side yards: two real ones lost part of their concrete and their raised beds, and scored 97 ----------

SIDE = prefs(area="left", side_use="path", lawn="no_lawn", change="balanced", labels={"style": "California native", "area": "Left side yard"})
CONCRETE = [[300, 600], [700, 600], [700, 1000], [300, 1000]]


def side_yard(walk=True):
    saved = [{"kind": "area", "label": "gravel strip along the fence", "points": [[0, 600], [300, 600], [300, 1000], [0, 1000]]}]
    return worker.yard_from(saved + ([{"kind": "walk", "label": "concrete walk", "points": CONCRETE}] if walk else []))


def test_a_side_yard_with_a_walk_gets_no_second_path():
    has, bare = worker.settled(SIDE, side_yard()), worker.settled(SIDE, side_yard(walk=False))
    assert has["side_walk"] and not bare["side_walk"] and not worker.settled(prefs(), side_yard())["side_walk"]
    brief = worker.gemini_instruction(has, {})
    assert "All of it stays" in brief and "a 3 ft stepping-stone or gravel path" not in brief and "Add no new walk" in brief
    assert "a 3 ft stepping-stone or gravel path" in worker.gemini_instruction(bare, {})
    assert "What it is for: dog run." in worker.side_lines({**has, "side_use": "dog"})
    assert not worker.settled({**SIDE, "features": ["path_walkway"]}, side_yard())["side_walk"]          # asked for a new one


def test_a_narrowed_side_walk_fails():
    base = Image.new("RGB", (800, 600), (120, 100, 80))
    ImageDraw.Draw(base).rectangle((240, 360, 560, 600), fill=(185, 185, 182))
    narrow = base.copy()
    _noise(ImageDraw.Draw(narrow), (240, 360, 340, 600), (90, 130, 60), 30, 41, step=6)

    def lost(picture):
        return compose.fidelity(base, jpeg(picture), None, FIT, street=False, walks=[CONCRETE])["walk_lost"]
    assert lost(base) == 0 and lost(narrow) > 0.2
    r = worker.measured(GOOD, {"walk_lost": lost(narrow)}, [])
    assert worker.failed_checks(r) == ["paving_preserved"] and worker.passed(worker.measured(GOOD, {"walk_lost": 0.05}, []))


def test_raised_beds_that_are_gone_are_put_back():
    r = worker.with_look(GOOD, {"missing": ["two wooden raised beds", "green bucket", "hose reel"]}, SIDE)
    assert worker.broken_rules(r) == ["built_missing"] and r["built_missing"] == ["two wooden raised beds"] and worker.can_touch_up(r)
    assert "two wooden raised beds" in worker.touch_up_instruction(r, SIDE) and "two wooden raised beds" in worker.retry_emphasis(r, SIDE)
    assert worker.passed(worker.with_look(GOOD, {"missing": ["terracotta pot"]}, SIDE))


def test_a_narrow_side_yard_is_let_in_and_gets_its_own_size():
    import photo_check
    seen = {"is_yard": True, "area_guess": "side", "yard_fraction": 0.2, "yard_width_ft": 4, "yard_depth_ft": 30, "yard_share": 0.15}
    out = photo_check.decide(seen)
    assert out["verdict"] == "ok" and (out["prefill"]["sqft_low"], out["prefill"]["sqft_high"]) == (50, 60)
    assert photo_check.decide({**seen, "area_guess": "front"})["verdict"] == "reject"
    assert photo_check.decide({**seen, "yard_fraction": 0.05})["verdict"] == "reject"


def test_no_bed_is_planned_on_the_concrete_along_the_house():
    has = worker.settled(SIDE, side_yard())
    text = worker.yard_block(side_yard(), False, False, True)
    assert "The only unpaved ground in this photo: gravel strip along the fence" in text and "or the bed along the house" not in text
    said = {"zones": [{"where": "Narrow bed along the house wall, full length", "design": "Drifts of deer grass and sage in mulch."},
                      {"where": "Gravel strip along the fence", "design": "Cleveland sage and blue-eyed grass in gravel."}],
            "picture": "Along the house wall a low bed of deer grass runs the full length. By the fence, sage rises from gravel.",
            "change_area": "only the ground beside the walk"}

    def cleaned(p, yard, **more):
        return worker.clean_plan({**json.loads(json.dumps(said)), **more}, p, yard)
    plan = cleaned(has, side_yard())
    assert [z["where"] for z in plan["zones"]] == ["Gravel strip along the fence"]
    assert plan["picture"] == "By the fence, sage rises from gravel." and plan["change_area"] == "only gravel strip along the fence"
    assert cleaned(has, side_yard(), zones=said["zones"][:1])["zones"][0]["where"] == "gravel strip along the fence"
    # Bare ground along the house may be planted, and so may a side yard without a walk.
    assert len(cleaned(has, {**side_yard(), "labels": ["soil bed along the house wall"]})["zones"]) == 2
    assert len(cleaned(worker.settled(SIDE, side_yard(walk=False)), side_yard(walk=False))["zones"]) == 2


def test_a_slab_at_the_near_end_is_not_the_way_through():
    slab = [[300, 900], [700, 900], [700, 1000], [300, 1000]]
    assert not worker.settled(SIDE, {**side_yard(), "walks": [slab]})["side_walk"] and worker.settled(SIDE, side_yard())["side_walk"]


def test_a_back_yards_patio_is_measured_unless_a_new_one_was_asked_for():
    yard = side_yard()
    assert worker.paving_to_measure(prefs(area="back"), yard) == yard["walks"]
    assert not worker.paving_to_measure(prefs(area="back", features=["patio_seating"]), yard)
    assert not worker.paving_to_measure(prefs(), yard)
    assert "bare, at their full size" in worker.gemini_instruction(prefs(area="back"), {})


def test_built_things_are_named_kept_and_checked():
    import photo_check
    bed = "wooden raised bed by the fence"
    out = photo_check.decide({"is_yard": True, "area_guess": "side", "yard_fraction": 0.5, "built_things": [bed, ""]})
    assert out["built"] == [bed]
    p = worker.settled(SIDE, {**side_yard(), "built": out["built"]})
    assert bed in worker.gemini_instruction(p, {}) and bed in worker.yard_block({**side_yard(), "built": [bed]})
    assert worker.broken_rules(worker.with_look(GOOD, {"built": {bed: "gone"}}, p)) == ["built_missing"]
    assert worker.passed(worker.with_look(GOOD, {"built": {bed: "there"}}, p))


STONES = {"plants": [{"name": "Cleveland sage"}, {"name": "Deer grass"}], "materials": ["light gray concrete pavers", "bark mulch"],
          "zones": [{"where": "Gravel strip along the fence", "design": "6 Cleveland sage in gravel mulch along the strip."},
                    {"where": "Center of the side yard, from gate to back fence", "design": "3-foot-wide stepping-stone or gravel path."}],
          "picture": "Sage rises from gravel by the fence. Down the center, a clear 3-foot-wide stepping-stone path runs the full length.",
          "focal_point": "Boulders mid-yard along the house wall.", "design_summary": "A native passage garden.", "change_area": "only the concrete"}


def test_a_side_plan_with_a_second_path_is_asked_for_again(monkeypatch):
    has, asked = worker.settled(SIDE, side_yard()), []
    good = {**STONES, "zones": STONES["zones"][:1], "picture": "Sage rises from gravel by the fence.", "focal_point": "A group of sage."}

    def plan(answers):
        asked.clear()
        monkeypatch.setattr(worker, "make_plan", lambda *a, again="", **k: (asked.append(again), json.loads(json.dumps(answers.pop(0))))[1])
        return worker.plan_design(b"p", has, {}, "", yard=side_yard())
    assert plan([STONES, good])["focal_point"] == "A group of sage." and asked == ["", worker.PAVED_AGAIN]
    assert plan([good])["change_area"] == "only gravel strip along the fence" and len(asked) == 1
    left = plan([STONES, STONES])                               # it insists: the beds and the path are taken out
    assert [z["where"] for z in left["zones"]] == ["Gravel strip along the fence"] and left["materials"] == ["bark mulch"]
    assert left["picture"] == "Sage rises from gravel by the fence." and left["focal_point"] == ""
    only = plan([{**STONES, "zones": STONES["zones"][1:]}] * 2)
    assert only["zones"] == [{"where": "gravel strip along the fence", "design": "Groups of Cleveland sage, Deer grass, in mulch or gravel."}]
