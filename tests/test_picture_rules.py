"""v27 (ADR-0034): must-pass rules before points, at most three drawings, and a fresh start for the third."""
import json

import pytest
from test_v25 import FIT, GOOD, YARD  # noqa: F401
from test_v26 import BUSH, SEEN, garage_scene, planted, prefs

import align
import gemini
import worker
from test_paving import jpeg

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
