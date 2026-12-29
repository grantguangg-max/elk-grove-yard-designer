"""v29.5 (ADR-0060): the walk along the house, and a fountain that is there."""
import io

import pytest
from PIL import Image, ImageDraw

import api
import compose
import options
import worker
from options import validate_prefs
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
    (CHECK, [LAWN], [{"label": "narrow walk"}], ["walk", "area"], 2), (CHECK, [LAWN, WALK], [WALK, WALK], ["walk", "walk", "area"], 2), (CHECK, [LAWN, WALK], [], ["area", "walk"], 2),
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


FIT = {"dx": 0.0, "dy": 0.0, "scale": 1.0, "agreement": 0.9}


def yard_with_walk(buried=0.0, warm=False):
    """A lawn with a narrow concrete walk along the house, and plants over a share of it. warm: in evening light."""
    im = Image.new("RGB", (1024, 768), (110, 140, 70))
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 0, 1024, 380), fill=(200, 180, 150))
    paving = (190, 160, 125) if warm else (165, 165, 162)
    draw.rectangle((820, 380, 1024, 768), fill=paving)
    draw.rectangle((200, 400, 800, 412 if warm else 424), fill=paving)
    draw.rectangle((200, 396, 200 + 600 * buried, 460), fill=(70, 50, 110))
    return im


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("buried,fails", [(0, False), (0.35, False), (0.9, True)])
def test_a_buried_front_walk_fails(buried, fails, warm):
    out = io.BytesIO()
    yard_with_walk(buried, warm).save(out, "JPEG", quality=92)
    loose = [[x / 1.024, y / 0.768] for x, y in ((185, 385), (815, 385), (815, 440), (185, 440))]
    door = [[x / 1.024, y / 0.768] for x, y in ((830, 200), (1014, 200), (1014, 380), (830, 380))]
    facts = compose.fidelity(yard_with_walk(0, warm), out.getvalue(), None, FIT, front_walks=[loose], garage=[door])
    r = worker.measured(GOOD, {**facts, "covered": 0.0, "edges": 0.9}, [])
    assert abs(facts["front_walk"] - buried) < 0.12 and (r.get("walk_buried") is True) == fails
    assert worker.passed(r) != fails and worker._ok(r, "paving_preserved") != fails
    prefs = {"area": "front", "style": "california_native", "features": [], "labels": {"style": "x"}, "walk_line": "It runs along the house."}
    assert ("along the house" in worker.retry_emphasis(worker.all_problems([r, GOOD]), prefs)) == fails and not worker.can_touch_up(r)
    assert ("walk to your front door" in worker.friendly_note(r)) == fails


def test_a_front_walk_is_only_measured_when_no_new_way_was_asked_for():
    yard = {"walks": [[[0, 0], [1, 0], [1, 1]]]}
    assert worker.front_walks({"area": "front", "features": ["fountain"]}, yard) == yard["walks"]
    assert worker.front_walks({"area": "front", "features": ["path_walkway"]}, yard) == () == worker.front_walks({"area": "back", "features": []}, yard)


LONG = {"walks": [[[200, 500], [800, 500], [800, 530], [200, 530]]], "walk_labels": ["walk along the house"], "labels": ["front lawn"], "plants": []}


def test_the_plan_and_the_drawing_know_where_the_walk_is():
    prefs = {"area": "front", "features": ["fountain"], "keep": []}
    line = worker.walk_line(prefs, LONG)
    assert "(walk along the house)" in line and "from the left to the right" in line and "street side" in line
    assert "street side" not in worker.walk_line(prefs, {**LONG, "walks": [[[500, 500], [540, 500], [540, 900], [500, 900]]]})
    assert worker.walk_line({**prefs, "features": ["path_walkway"]}, LONG) == "" == worker.walk_line(prefs, None)
    assert worker.settled(prefs, LONG)["walk_line"] == line


def test_the_drawing_gets_a_map_of_the_walk():
    prefs = validate_prefs({"area": "front", "sqft": 500, "style": "california_native", "features": ["fountain"]})
    prefs = worker.settled(prefs, LONG)
    with_map, without = (worker.gemini_instruction(prefs, {}, walk_map=m) for m in (True, False))
    assert worker.WALK_MAP_RULE in with_map and "Edit the first photo" in with_map and worker.WALK_MAP_RULE not in without and prefs["walk_line"] in without
    assert prefs["walk_line"] not in worker.gemini_instruction(prefs, {}, marked=True)
    assert "The THIRD image" in worker.gemini_instruction(prefs, {}, walk_map=True, reference="Back yard")


@pytest.mark.parametrize("text,left", [
    ("Stone fountain as focal point, 3 manzanita, 5 sage, and 4 deergrass; fill with bark mulch.", "3 manzanita, 5 sage, 4 deergrass; fill with bark mulch."),
    ("Set the fountain first; then plant the natives and mulch.", "Plant the natives and mulch."),
    ("Small stone fountain, ringed by 6 Cleveland sage (3 ft apart) and 8 California fuchsia.", "Plant 6 Cleveland sage and 8 California fuchsia."),
    ("Sage around the fountain, which bubbles softly. Mulch.", "Mulch.")])
def test_only_the_part_with_the_feature_goes(text, left):
    out = options.without_features({"zones": [{"where": "right", "design": text}], "phasing": text, "design_summary": ""}, ["fountain"])
    assert out["phasing"] == left and out["zones"][0]["design"] == "The picture shows this area without the fountain. " + left


@pytest.mark.parametrize("objects,found,unsure", [
    ([{"what": "stone column or pillar", "water": False, "long_and_low": False}], ["fountain"], []),
    ([{"what": "stacked wall", "long_and_low": True}, {"what": "boulder"}], ["seat_walls"], ["fountain"]),
    ([{"what": "boulder", "water": True}], ["fountain"], []), ([{"what": "large boulder"}, "x"], [], ["fountain"]), ([], [], []),
    (None, [], ["seat_walls", "fountain"])])
def test_a_closer_look_comes_before_missing(monkeypatch, objects, found, unsure):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, *a, **k: asked.append(images) or {"objects": objects})
    out = io.BytesIO()
    yard_with_walk().save(out, "JPEG")
    yard = {"areas": [[[300, 600], [700, 600], [700, 900], [300, 900]]]}
    assert worker.seen_closer(out.getvalue(), out.getvalue(), yard, ["seat_walls", "fountain"]) == (found, unsure)
    assert Image.open(io.BytesIO(asked[0][0])).size[0] == 1024
    assert worker.seen_closer(b"", b"", yard, ["fire_pit"]) == ([], []) and len(asked) == 1


def test_only_what_is_still_missing_stays_missing(monkeypatch):
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    monkeypatch.setattr(worker, "look", lambda *a, **k: NOT_SEEN)
    monkeypatch.setattr(worker, "seen_closer", lambda p, i, y, missing: ([], ["fountain"]))
    prefs = {"area": "front", "features": ["seat_walls", "fountain"], "keep": [], "labels": {}}
    assert worker.judge(b"", b"", prefs, {}, {}, None, {})["features_missing"] == ["seat_walls"]
    monkeypatch.setattr(worker, "seen_closer", lambda p, i, y, missing: (["seat_walls"], ["fountain"]))
    r = worker.judge(b"", b"", prefs, {}, {}, None, {})
    assert worker.passed(r) and r["features_unsure"] == ["fountain"]
