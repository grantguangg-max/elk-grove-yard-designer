"""v27 (ADR-0034): must-pass rules before points, at most three drawings, and a fresh start for the third."""
import json

import pytest
from test_v25 import FIT, GOOD, YARD  # noqa: F401
from test_v26 import BUSH, SEEN, garage_scene, planted, prefs

import align
import gemini
import worker
import compose
from PIL import ImageDraw
from test_paving import _noise, jpeg

ALL_MUST = {"scene_moved": True, "house_preserved": False, "garage_preserved": False, "kept_items_present": False, "hidden_revealed": True,
            "path_missing": True, "wrong_path": "tan granite", "lawn_missing": True}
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
    assert worker.look(b"a", b"b", prefs(), {}) == {} and len(asked) == 1            # nothing to look for: no call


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
