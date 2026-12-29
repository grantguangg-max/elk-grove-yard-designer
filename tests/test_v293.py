"""v29.3 (ADR-0058): the "Build it yourself" part of the printable plan."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "web/howto.js").read_text()


def test_the_plan_page_has_the_guide_before_the_rebate_pack():
    html = (ROOT / "web/plan.html").read_text()
    assert html.index('id="pl-howto"') < html.index('id="pl-rebate"')
    assert html.index("/howto.js") < html.index("/plan.js")          # plan.js uses it
    assert 'YardVizHowTo.render($("#pl-howto"), p)' in (ROOT / "web/plan.js").read_text()


def test_the_path_amounts_are_right():
    """10 ft of a 4 ft wide path is 40 sq ft; a cubic yard covers 324 sq ft one inch deep."""
    found = re.findall(r"(\d(?:\.\d+)?)(?: to (\d(?:\.\d+)?))? cu yd of [\w ]+? \((\d(?:\.\d+)?)(?: to (\d(?:\.\d+)?))? in\)", JS)
    assert len(found) == 8
    for low, high, inches, more in found:
        assert abs(float(low) - 40 * float(inches) / 324) < 0.03
        if high:
            assert abs(float(high) - 40 * float(more) / 324) < 0.03


def test_the_first_step_protects_the_rebate():
    steps = JS[JS.index("var STEPS"):JS.index("var PATH_STEPS")]
    assert steps.index("Wait for the City") < steps.index("811") < steps.index("Remove or cover the lawn")


def test_it_promises_no_construction_plan():
    assert "not a construction plan" in JS and "licensed contractor" in JS
    assert "$" not in JS.replace('$("', "")                           # costs come only from the estimate


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_plan_scripts_can_be_read():
    for name in ("howto.js", "plan.js"):
        out = subprocess.run(["node", "--check", str(ROOT / "web" / name)], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
