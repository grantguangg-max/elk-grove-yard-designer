"""v27.2: the plan has no tree the picture lacks, and none of our own measures. From six live designs of 2026-12-27."""
import pytest

import align
import gemini
import plan as plan_text
import trees
import worker
from test_paving import jpeg
from test_v25 import GOOD
from test_v26 import garage_scene, planted, prefs as base_prefs



def prefs():
    return {"avoid": [], "uses": [], **base_prefs()}


def test_the_edge_of_the_photo_is_no_place_for_a_tree():
    kept = {"points": [[300, 400], [600, 400], [600, 600], [300, 600]]}
    yard = {"plants": [kept], "areas": [[[200, 600], [1000, 600], [1000, 900], [200, 900]]], "garage": [[[700, 300], [900, 300], [900, 600], [700, 600]]]}
    assert trees.room(yard) == []                          # was 96% to 100% of the way across


@pytest.mark.parametrize("text,want", [
    ("Focal point: 1 multi-trunk western redbud (15–20 ft mature, planted at 96–100% across photo from left edge). Underplant with 7 lavender.",
     "Focal point: 1 multi-trunk western redbud (15–20 ft mature). Underplant with 7 lavender."),
    ("One redbud planted at the center-left of the lawn where its trunk stands between 96–100% of the way across the photo from the left edge. Mulch.",
     "One redbud planted at the center-left of the lawn. Mulch."),
    ("Mix in 20 to 30% compost.", "Mix in 20 to 30% compost.")])
def test_our_own_measure_never_reaches_the_plan_people_read(text, want):
    assert trees.without_percents(text) == want


def quality(monkeypatch, seen, plan, p):
    monkeypatch.setattr(worker, "look", lambda *a, **k: seen)
    return worker.with_look({"house_preserved": True}, seen, p)


def test_the_open_question_says_if_a_new_tree_was_drawn(monkeypatch):
    assert quality(monkeypatch, {"new_tree": False}, {}, prefs())["new_tree_seen"] is False
    assert "new_tree_seen" not in quality(monkeypatch, {"new_tree": "unsure"}, {}, prefs())


@pytest.mark.parametrize("seen,notes,left_out", [(False, "", True), (True, "", False), (None, "", False), (False, "Please add a tree", False)])
def test_a_tree_the_picture_lacks_leaves_the_plan(monkeypatch, seen, notes, left_out):
    base = garage_scene()
    plan = {"plants": [{"name": "Western redbud"}, {"name": "Deer grass"}], "design_summary": "Grasses in drifts. A redbud is the focal point.",
            "picture": "A western redbud rises among boulders. Deer grass fills the lawn.", "zones": [
                {"where": "lawn", "design": "One western redbud (15 gal). 9 Deer grass in mulch."}]}
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (jpeg(planted(base)), "image/jpeg"))
    monkeypatch.setattr(worker, "review", lambda *a, **k: {**GOOD, **({} if seen is None else {"new_tree_seen": seen})})
    p = {**prefs(), "notes": notes}
    _image, quality = worker.render_with_review(align.to_jpeg(base), p, plan, base=base)
    assert bool(quality.get("tree_left_out")) is left_out
    if left_out:
        shown = worker.public_plan(trees.optional(plan), p)
        assert [bool(x.get("optional")) for x in shown["plants"]] == [True, False] and "doesn't show this tree" in shown["plants"][0]["why"]
        assert shown["zones"][0]["design"] == "The picture shows this area without the tree. One western redbud (15 gal). 9 Deer grass in mulch."
        assert plan_text._names({"analysis": shown}) == ["Deer grass"]


def test_stepping_stones_that_no_area_mentions_leave_the_materials():
    def materials(zone, p):
        plan = {"zones": [{"where": "lawn", "design": zone}], "materials": ["Bark mulch", "Stepping stones through planting areas"], "design_summary": "x"}
        return worker.clean_plan(plan, p)["materials"]
    assert materials("Drifts of lavender in bark mulch.", prefs()) == ["Bark mulch"]
    assert len(materials("Drifts of lavender around stepping stones.", prefs())) == 2
