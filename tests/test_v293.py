"""v29.3 (ADR-0058): the "Build it yourself" part of the printable plan."""
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "web/howto.js").read_text()


def test_the_plan_page_has_the_guide_before_the_rebate_pack():
    html = (ROOT / "web/plan.html").read_text()
    assert html.index('id="pl-howto"') < html.index('id="pl-rebate"')
    assert html.index("/plantart.js") < html.index("/howto.js") < html.index("/plan.js")          # plan.js uses it
    assert 'YardVizHowTo.render($("#pl-howto"), p, tick)' in (ROOT / "web/plan.js").read_text()


def node(code):
    run = 'global.window = {};' + "".join((ROOT / "web" / n).read_text() + "\n" for n in ("plantart.js", "howto.js")) + code
    out = subprocess.run(["node", "-e", run], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_path_amounts_are_right():
    """A cubic yard covers 324 sq ft one inch deep. Amounts round up, never down."""
    got = node("var h = window.YardVizHowTo; console.log(JSON.stringify([[10, 4], [27, 3], [60, 4]].map(function (s) {"
               "return h.PATHS.map(function (p) { return [p.layers || [], h.amounts(p, s[0], s[1]), s[0] * s[1]]; }); })));")
    checked = 0
    for size in got:
        for layers, amounts, sqft in size:
            for (what, low, high, kind), (amount, _, _) in zip(layers, amounts):
                if kind in ("paver", "stone"):
                    assert amount == f"{math.ceil(sqft * 1.1 - 1e-9)} sq ft"
                    continue
                for inches, said in zip([low, high], amount.replace(" cu yd", "").split(" to ")):
                    assert 0 <= float(said) - sqft * inches / 324 < 0.11, (what, sqft, amount)
                    checked += 1
    assert checked == 30
    assert got[0][2][1][0][0] == "4 to 5" and got[0][3][1][2][0] == "0.5 to 0.75 cu yd"


def test_the_first_step_protects_the_rebate():
    steps = JS[JS.index("var STEPS"):JS.index("var PATH_STEPS")]
    assert steps.index("Wait for the City") < steps.index("Call 811") < steps.index("Remove or cover the lawn")


def test_it_promises_no_construction_plan():
    assert "not a construction plan" in JS and "licensed contractor" in JS
    assert "$" not in JS.replace('$("', "")                           # costs come only from the estimate


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_plan_scripts_can_be_read():
    for name in ("plantart.js", "howto.js", "plan.js"):
        out = subprocess.run(["node", "--check", str(ROOT / "web" / name)], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
