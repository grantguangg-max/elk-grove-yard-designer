"""v28.2 (ADR-0046): the plant list closes without a pick, and the features fit the yard."""
import re
import subprocess
import json
import shutil
from pathlib import Path

import pytest

import options

WEB = Path(__file__).resolve().parents[1] / "web"


def script(name):
    return (WEB / name).read_text()


def test_the_plant_list_closes_on_a_press_outside_escape_or_a_second_press():
    js = script("plants.js")
    assert '"pointerdown", pressedOutside, true' in js and '"keydown", pressedEscape' in js
    assert "if (wasOpen === true) { open(false); }" in js
    assert 'addEventListener("blur"' not in js   # the old way: never fired when a filter button had opened the list


def why_not(cases):
    """Runs the page's own rules: [(feature, kind, check, prefs, show all)]."""
    node = shutil.which("node")
    if not node:
        pytest.skip("needs node")
    js = script("design.js")
    rules = js[js.index("  var NOT_IN = "):js.index("  function fitFeatures(")]
    run = rules + ("console.log(JSON.stringify(%s.map(function (c) { var f = yardFacts(c[2], c[3]); f.all = !!c[4]; "
                   "return whyNot(c[0], c[1], f); })))" % json.dumps(cases))
    return json.loads(subprocess.run([node, "-e", run], capture_output=True, text=True, check=True).stdout)


def test_features_fit_the_kind_of_yard():
    offered = lambda kind: [f for f, why in zip(options.FEATURES, why_not([(f, kind, {}, None) for f in options.FEATURES])) if not why]
    everything = list(options.FEATURES)
    assert offered("back") == everything and offered("other") == everything
    assert offered("front") == [f for f in everything if f != "fire_pit"]
    assert offered("left") == offered("right") == [f for f in everything if f not in ("fire_pit", "patio_seating", "shade_tree", "seat_walls", "fountain")]


def test_features_the_photo_already_shows_or_has_no_room_for_are_left_out():
    walk = {"prefill": {"entry_walk": "good"}}
    tree = {"prefill": {"keep_candidates": ["Large oak tree"]}}
    small_tree = {"prefill": {"keep_candidates": ["Young tree by the walk"]}}
    beds = {"built": ["wooden raised bed by the fence"]}
    small = {"prefill": {"sqft_high": 140}}
    assert why_not([
        ("path_walkway", "front", walk, None), ("path_walkway", "back", walk, None),
        ("path_walkway", "front", {"prefill": {"entry_walk": "narrow"}}, None),
        ("shade_tree", "front", tree, None), ("shade_tree", "front", small_tree, None),
        ("shade_tree", "back", {"prefill": {"keep_candidates": ["Mature trees beyond fence"]}}, None),
        ("vegetable_beds", "back", beds, None), ("patio_seating", "back", small, None), ("fire_pit", "back", small, None),
        ("shade_tree", "front", tree, None, True),                            # "Show them anyway"
        ("fire_pit", "front", {}, None, True),                                # not for the wrong kind of yard
        ("fire_pit", "front", {}, {"features": ["fire_pit"]}),                # changing a design that has one
    ]) == ["photo", "", "", "photo", "", "", "photo", "photo", "photo", "", "yard", ""]


def test_the_list_follows_the_area_and_says_what_it_left_out():
    js, html = script("design.js"), script("design.html")
    change = js[js.index("  function onAreaChange("):js.index("  function syncSideKeep(")]
    assert change.index("fitFeatures(initial)") < change.index("updatePathHint()")
    assert 'id="features-left" hidden' in html and 'id="features-show">Show them anyway' in html
    assert set(re.findall(r'name="features" value="(\w+)"', html)) == set(options.FEATURES)
