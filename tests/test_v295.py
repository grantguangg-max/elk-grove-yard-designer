"""v29.5 (ADR-0060): the walk along the house, and a fountain that is there."""
import pytest

import api
import options
import worker
from test_v25 import GOOD

LAWN, WALK = {"kind": "area", "label": "lawn"}, {"kind": "walk", "label": "walk by the house"}
CHECK = {"check": {"prefill": {"area": "front", "keep_candidates": ["Front walk to door"], "entry_walk": "none"}}}


class Outliner:
    WALK_PROMPT = "walk"

    def __init__(self, first, second):
        self.first, self.second, self.asked = first, second, []

    def segment_yard(self, jpeg, timeout=22, prompt="all"):
        self.asked.append(prompt)
        found = self.second if prompt == "walk" else self.first
        if isinstance(found, Exception):
            raise found
        return found


@pytest.mark.parametrize("photo,first,second,kinds,asked", [
    (CHECK, [LAWN], [{"label": "narrow walk"}], ["walk", "area"], 2), (CHECK, [LAWN, WALK], [WALK, WALK], ["area", "walk"], 2),
    (CHECK, [LAWN], ValueError("slow"), ["area"], 2), ({"check": {"prefill": {"area": "front", "entry_walk": "none"}}}, [LAWN], [WALK], ["area"], 1),
    ({"check": {"prefill": {"area": "back", "keep_candidates": ["Garden path"]}}}, [LAWN], [WALK], ["area"], 1),
    ({"check": {"prefill": {"area": "front", "entry_walk": "good"}}}, [LAWN], [WALK], ["walk", "area"], 2)])
def test_a_walk_that_was_left_out_is_asked_for(photo, first, second, kinds, asked):
    model = Outliner(first, second)
    assert [i["kind"] for i in api._outlines(photo, b"", model)] == kinds and len(model.asked) == asked


NOT_SEEN = {"things": {"low stone wall": "", "fountain, or a rock or bowl with running water": ""}}


@pytest.mark.parametrize("said,missing", [
    ({"seat_walls": "left bed", "fountain": "stone column under the window"}, []), ({"seat_walls": "left bed", "fountain": ""}, ["fountain"]),
    ({"seat_walls": "None.", "fountain": "not visible"}, ["seat_walls", "fountain"]), (None, ["seat_walls", "fountain"])])
def test_a_fountain_is_missing_only_when_all_three_answers_miss_it(said, missing):
    prefs = {"area": "front", "features": ["seat_walls", "fountain"], "keep": [], "labels": {"style": "x", "area": "Front yard"}}
    r = worker.settle_objects({**GOOD, "added_objects": [], "asked_for": said}, prefs)
    assert (worker.with_look(r, NOT_SEEN, prefs).get("features_missing") or []) == missing


def test_only_what_was_asked_for_is_asked():
    assert worker.features_question({"features": ["fire_pit"]}) == ""
    assert '"fountain"' in worker.features_question({"features": ["fountain"]}) and "seat_walls" not in worker.features_question({"features": ["fountain"]})


def test_a_feature_that_was_left_out_leaves_the_words_too():
    plan = {"design_summary": "Calm native beds. A stone fountain is the focal point.", "phasing": "Install the fountain first. Then plant.", "materials": [],
            "zones": [{"where": "right", "design": "Stone garden fountain as focal point. Manzanita in drifts."}, {"where": "left", "design": "Sage."}]}
    out = options.without_features(plan, ["fountain"])
    assert out["design_summary"] == "The picture and the cost leave out the fountain. Calm native beds." and out["phasing"] == "Then plant."
    assert out["zones"][0]["design"] == "The picture shows this area without the fountain. Manzanita in drifts." and out["zones"][1]["design"] == "Sage."
