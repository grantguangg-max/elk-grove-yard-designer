"""v28.4 (ADR-0048): features suggested from the photo, and the ones that may not fit the budget last."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import estimate
import options
import photo_check
from conftest import GOOD_CHECK

JS = (Path(__file__).resolve().parents[1] / "web" / "design.js").read_text()


def ideas(facts, **answer):
    got = photo_check.decide({**GOOD_CHECK, **answer, "yard_facts": facts})["prefill"]["feature_ideas"]
    assert all(i["feature"] in options.FEATURES and 5 < len(i["why"]) <= 40 for i in got)
    return [i["feature"] for i in got]


BIG = {"sqft_low": 900, "sqft_high": 1200}


def test_the_facts_choose_the_ideas():
    bare = {"trees": "none", "seating": "none", "ground": "bare dirt"}
    assert ideas(bare, area_guess="back", **BIG) == ["patio_seating", "shade_tree", "drip_irrigation", "vegetable_beds", "fire_pit"]
    assert ideas({"trees": "large", "seating": "yes", "ground": "lawn"}, area_guess="back", sun_guess="part_shade", sqft_low=300, sqft_high=400) == []
    assert ideas({"trees": "none", "steps": True, "ground": "lawn"}, entry_walk="good") == ["shade_tree", "lighting"]
    assert ideas({"trees": "small", "steps": False, "ground": "beds"}, entry_walk="none") == ["path_walkway"]
    assert ideas({"trees": "small", "ground": "beds"}, entry_walk="none", walk_from_sidewalk=True) == []
    assert ideas({"side_walk": "none", "trees": "none", "seating": "none"}, area_guess="side") == ["path_walkway"]
    assert ideas({"side_walk": "yes", "trees": "none", "seating": "none"}, area_guess="side") == []
    dirt = {"trees": "small", "ground": "bare dirt"}                   # said of mulch with young plants (a live front yard)
    whys = lambda **k: [i["why"] for i in photo_check.decide({**GOOD_CHECK, "yard_facts": dirt, **k})["prefill"]["feature_ideas"]]  # noqa: E731
    assert whys(summary="A front yard featuring mulch beds.", keep_candidates=["Young landscape plantings"]) == ["Young plants need steady water"]
    assert whys(summary="A bare front yard.", keep_candidates=[]) == ["Easiest to lay before you plant"]
    assert whys(summary="A front yard with mulch beds.", keep_candidates=[]) == []
    assert "fire_pit" not in ideas(bare, area_guess="front", **BIG) and "patio_seating" not in ideas(bare, area_guess="front", **BIG)


@pytest.mark.parametrize("value", [None, "none", [], [None], {"trees": 3}])
def test_an_odd_answer_suggests_nothing(value):
    assert ideas(value) == [] and photo_check.decide(GOOD_CHECK)["prefill"]["feature_ideas"] == []


def test_the_question_asks_for_facts_and_names_no_idea():
    text = photo_check.QUESTION.split('"yard_facts"')[1]
    assert all(f'"{k}"' in text for k in ("trees", "seating", "steps", "ground", "side_walk", "bare dirt", "slab"))
    assert "suggest" not in text and "feature_ideas" not in photo_check.QUESTION


def test_the_page_uses_the_prices_and_budgets_of_the_estimate():
    prices = JS[JS.index("var FEATURE_FROM = {"):JS.index("var BUDGET_TOP")]
    assert {k: int(v) for k, v in re.findall(r"(\w+): (\d+)", prices)} == {k: v[0] for k, v in estimate.FEATURE_ADDERS.items()}
    tops = JS[JS.index("var BUDGET_TOP = {"):JS.index("/** Alone it would take")]
    assert {k: int(v) for k, v in re.findall(r'"?(\w+)"?: (\d+)', tops)} == {k: v["max"] for k, v in options.BUDGETS.items() if v["max"]}


def test_suggestions_follow_the_yard_and_the_budget():
    node = shutil.which("node")
    if not node:
        pytest.skip("needs node")
    fill = {"area": "front", "keep_candidates": ["Large oak tree"], "feature_ideas": [
        {"feature": f, "why": "x"} for f in ("lighting", "shade_tree", "fire_pit", "drip_irrigation")]}
    rules = JS[JS.index("  var NOT_IN = "):JS.index("  function fitFeatures(")] + JS[JS.index("  var FEATURE_FROM"):JS.index("  /** Suggested first")]
    run = rules + ("var f = yardFacts(%s); console.log(JSON.stringify([['front','not_sure'],['front','under_5k'],['back','not_sure']]"
                   ".map(function (c) { return ideasFor(c[0], f, c[1]).map(function (i) { return i.feature; }); })))" % json.dumps({"prefill": fill}))
    out = json.loads(subprocess.run([node, "-e", run], capture_output=True, text=True, check=True).stdout)
    # A large oak is there already, a front yard gets no fire pit, lights are much for $5,000, and the reasons were about the front yard.
    assert out == [["lighting", "drip_irrigation"], ["drip_irrigation"], []]


def test_a_suggestion_is_never_ticked():
    lay = JS[JS.index("  function layFeatures()"):JS.index("  function syncSideKeep(")]
    assert ".checked =" not in lay and "textContent = idea.why" in lay
