"""v28.6 (ADR-0051): a tree behind the fence isn't this yard's to keep."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import options
import photo_check
import worker
from conftest import GOOD_CHECK
from test_v26 import prefs

JS = (Path(__file__).resolve().parents[1] / "web" / "design.js").read_text()
GROUND = [[0, 600], [1000, 600], [1000, 900], [0, 900]]


def plant(label, left, right):
    return {"label": label, "points": [[left, 100], [right, 100], [right, 700], [left, 700]]}


def yard(*plants):
    return {"areas": [GROUND], "plants": list(plants), "labels": ["Front lawn"]}


def test_trees_said_to_stand_elsewhere_leave_the_keep_list():
    said = ["Mature trees in background", "Mature trees beyond fence", "Neighbor's oak", "Large oak tree", "Shed behind the garage"]
    out = photo_check.decide({**GOOD_CHECK, "keep_candidates": said, "yard_facts": {"trees": "none"}})["prefill"]
    assert out["keep_candidates"] == ["Large oak tree", "Shed behind the garage"] and out["trees"] == "none"
    assert photo_check.decide({**GOOD_CHECK, "yard_facts": {"trees": 3}})["prefill"]["trees"] == ""


@pytest.mark.parametrize("name,plants,stays", [
    ("Mature trees on left side", [plant("small green bush left of window", 278, 321)], False),                  # the sloped yard
    ("Large shade tree on left", [plant("large mature tree in front yard", 1, 350)], True),                      # the stucco home
    ("Large mature oak tree", [plant("large mature oak tree on right lawn", 600, 963)], True),                   # the oak backyard
    ("Mature oak tree (left)", [plant("large green deciduous tree on right edge", 814, 982)], False),            # the postwar cottage
    ("Front entry walk with steps", [], True)])
def test_a_tree_is_kept_by_name_only_where_the_outlines_have_one(name, plants, stays):
    done = worker.settled({**prefs(), "keep": [name]}, yard(*plants))
    assert done["keep"] == ([name] if stays else [])
    assert worker.settled({**prefs(), "keep": [name]}, None)["keep"] == [name]                                  # no outlines, nothing to go by


def test_the_brief_keeps_every_real_tree_without_naming_a_wrong_one():
    plan = {"preserve": ["Mature deciduous tree on the left side of the yard, reaching to the roofline", "Wood fence", "White house",
                         "Front walk, shaded by a tree", "Small shrub"]}
    done = worker.settled({**prefs(), "keep": ["Mature trees on left side"]}, yard(plant("small bush", 300, 340)))
    kept = "; ".join(worker.kept_things(done, plan, {}))
    assert "Mature" not in kept and "mature" not in kept and "every tree that is in the photo, exactly where it is" in kept
    assert "Front walk, shaded by a tree" in kept
    seen = worker.settled({**prefs(), "keep": []}, yard(plant("shade tree", 100, 300)))
    assert "Mature deciduous tree on the left" in "; ".join(worker.kept_things(seen, plan, {}))


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_tree_elsewhere_does_not_hide_the_shade_tree():
    code = JS[JS.index("var NOT_IN = {"):JS.index("function fitFeatures")]
    run = code + """
    var f = function (keep, trees) { return whyNot("shade_tree", "front", yardFacts({prefill: {keep_candidates: [keep], trees: trees}})); };
    console.log(JSON.stringify([f("Mature trees in background", ""), f("Mature trees on left side", "small"), f("Large oak tree", "large"), f("Large oak tree", "")]));"""
    assert json.loads(subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout) == ["", "", "photo", "photo"]


def test_the_tree_words():
    assert options.TREE_NAME.search("Cypress accent trees") and not options.TREE_NAME.search("Treehouse steps")
    assert not re.search(r"\bbackground\b", str(options.on_this_lot(["Pine in the background"])))
