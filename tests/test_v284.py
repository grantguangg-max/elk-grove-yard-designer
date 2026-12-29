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


def ideas(value):
    return photo_check.decide({**GOOD_CHECK, "feature_ideas": value})["prefill"]["feature_ideas"]


def test_only_known_features_with_a_short_reason_are_kept():
    assert ideas([{"feature": "shade_tree", "why": " no shade on  the front windows. "}, {"feature": "pool", "why": "a big empty lawn"},
                  {"feature": "shade_tree", "why": "said twice already"}, {"feature": "lighting", "why": ""}, "lighting",
                  {"feature": "synthetic_turf", "why": "patchy lawn by the walk"}]) == [
        {"feature": "shade_tree", "why": "No shade on the front windows"}]
    many = [{"feature": f, "why": "seen in the photo"} for f in photo_check.IDEAS]
    assert [i["feature"] for i in ideas(many)] == list(photo_check.IDEAS[:3])


@pytest.mark.parametrize("value", [None, "none", {}, [None], [{"feature": ["x"], "why": 3}]])
def test_an_odd_answer_suggests_nothing(value):
    assert ideas(value) == []
    assert photo_check.decide(GOOD_CHECK)["prefill"]["feature_ideas"] == []


def test_the_question_names_the_same_features_as_the_code():
    text = photo_check.QUESTION.split('"feature_ideas"')[1].split('"people_visible"')[0]
    assert set(re.findall(r'"([a-z]+_[a-z]+|lighting)"', text)) == set(photo_check.IDEAS) < set(options.FEATURES)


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
