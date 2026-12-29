"""v28.1 (ADR-0045): the yard ends at the lot line, and strips of paving nobody asked for."""
import io

from PIL import Image, ImageDraw

import area
import compose
import worker
from tests.test_v28 import GOOD, back

W, H = 1448, 1086


def box(kind, x0, y0, x1, y1):
    return {"kind": kind, "label": kind, "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


LEFT = {"kind": "area", "label": "left lawn", "points": [[0, 545], [192, 536], [157, 645], [128, 755], [0, 755]]}
MIDDLE = {"kind": "area", "label": "middle lawn", "points": [[244, 536], [466, 536], [512, 753], [221, 753]]}
RIGHT = {"kind": "area", "label": "right lawn", "points": [[673, 536], [1000, 551], [1000, 741], [825, 741]]}
HOUSE = [box("garage_door", 466, 412, 668, 532), box("front_door", 202, 401, 243, 528), box("home", 142, 173, 713, 534)]
NEXT = [box("next_house", 0, 262, 119, 543), box("next_house", 706, 265, 1000, 548)]


def test_the_yard_is_cut_at_the_lot_line():
    whole = [LEFT, MIDDLE, RIGHT, *HOUSE, *NEXT]
    cut = area.trim_to_lot(whole, W, H)
    assert [a["label"] for a in area.split(cut)[0]] == ["left lawn", "middle lawn"]        # the far side of the driveway is left out
    assert area.ground_sqft(cut, W, H) < 0.75 * area.ground_sqft(whole, W, H)
    assert len([i for i in cut if i["kind"] == "next_ground"]) == 2
    assert area.trim_to_lot(cut, W, H) == cut                                              # only once
    yard = worker.yard_from(cut)
    assert len(yard["next_door"]) == 2 and len(yard["areas"]) == 2


def test_no_cut_without_a_neighbor_or_a_ruler():
    for items in ([LEFT, MIDDLE, RIGHT, *HOUSE], [LEFT, MIDDLE, RIGHT, HOUSE[2], *NEXT], [RIGHT, *HOUSE, *NEXT]):
        assert area.trim_to_lot(items, W, H) == items
    far = [box("next_house", 960, 265, 1000, 548)]                                         # a wide side yard is this home's
    assert "right lawn" in [a["label"] for a in area.split(area.trim_to_lot([LEFT, MIDDLE, RIGHT, *HOUSE, *far], W, H))[0]]


def test_changes_next_door_are_measured():
    photo = Image.new("RGB", (800, 600), (90, 130, 60))
    ground = [[[600, 600], [1000, 600], [1000, 1000], [600, 1000]]]
    design = photo.copy()
    ImageDraw.Draw(design).rectangle((560, 420, 700, 520), fill=(60, 60, 140))

    def facts(picture):
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=95)
        return compose.fidelity(photo, out.getvalue(), [[[0, 600], [550, 600], [550, 1000], [0, 1000]]], {"dx": 0, "dy": 0, "scale": 1.0}, next_door=ground)
    assert facts(photo)["next_door"] == 0 and facts(design)["next_door"] > compose.NEXT_DOOR
    assert worker.measured(dict(GOOD), facts(design), [])["next_door_changed"] is True
    assert "next_door_changed" not in worker.measured(dict(GOOD), facts(photo), [])


def test_a_strip_of_paving_nobody_asked_for():
    front = {**back(), "area": "front", "features": []}
    front["labels"] = {**front["labels"], "area": "Front yard"}
    assert worker.NO_STRIP in worker.gemini_instruction(front, {})
    photo, yard = Image.new("RGB", (1448, 1086), (110, 130, 60)), [[[0, 500], [1000, 500], [1000, 1000], [0, 1000]]]

    def strip(*band):
        design = photo.copy()
        ImageDraw.Draw(design).rectangle(band, fill=(222, 208, 190))
        return compose._strip(photo, design, yard)
    assert strip(350, 700, 680, 712) > compose.STRIP_LONG
    assert strip(350, 700, 680, 800) == 0 and strip(350, 700, 400, 712) < compose.STRIP_LONG and strip(350, 100, 680, 112) == 0
    bad = worker.measured(dict(GOOD), {"strip": 0.2}, [])
    assert not worker.passed(bad) and worker.can_touch_up(bad) and "narrow paved strip" in worker.touch_up_instruction(bad, front)
    assert "strip along a bed" in worker.friendly_note(bad) and worker.passed(worker.measured(dict(GOOD), {"strip": 0.04}, []))


def test_a_new_walk_is_told_where_the_door_is():
    yard = worker.yard_from([LEFT, MIDDLE, *HOUSE, {"kind": "walk", "label": "walk", "points": [[202, 530], [243, 530], [243, 560], [202, 560]]}])
    prefs = worker.settled({**back(), "area": "front", "features": ["path_walkway"]}, yard)
    line = worker.walkway_line(prefs)
    assert "about 22% of the way across" in line and "joins it right below the door" in line
    assert "% of the way" not in worker.walkway_line({"area": "front", "features": ["path_walkway"]})


def test_the_lawn_next_door_is_known_when_the_model_left_it_out():
    cut = area.trim_to_lot([LEFT, MIDDLE, *HOUSE, *NEXT], W, H)
    right = [i for i in cut if i["kind"] == "next_ground" and i["points"][0][0] > 500]
    assert len(right) == 1 and right[0]["points"][0][0] == 706 and len(area.split(cut)[0]) == 2
