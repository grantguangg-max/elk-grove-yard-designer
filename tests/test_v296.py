"""v29.6 (ADR-0061): the shopping list and guide as cards and drawings."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import plant_facts
import plants

WEB = Path(__file__).resolve().parents[1] / "web"
ART = (WEB / "plantart.js").read_text()


def test_the_drawing_comes_from_our_plant_list():
    sage = plant_facts.drawing("Cleveland sage")
    assert sage == {"id": "cleveland-sage", "kind": "shrub", "height": sage["height"], "leaf": "gray", "flower": "purple", "spike": True, "months": "May to June"}
    assert plant_facts.drawing("Western redbud")["kind"] == "tree"
    assert plant_facts.drawing("Some plant nobody listed") == {}


def test_every_plant_on_the_list_can_be_drawn():
    flowers, leaves = (set(re.findall(r"(\w+): \"#", re.search(rf"var {n} = {{(.*?)}}", ART).group(1))) for n in ("FLOWERS", "LEAVES"))
    for p in plants.catalog():
        look = plant_facts.drawing(p["name"])
        if look:
            assert look["leaf"] in leaves and look.get("flower", "purple") in flowers, p["name"]
            assert look["kind"] == "lawn" or f"    {look['kind']}: function" in ART, p["name"]


def test_the_sample_plan_draws_the_same_way():
    for p in json.loads((WEB / "examples/sample-plan.json").read_text())["shopping"]["plants"]:
        assert p["look"] == plant_facts.drawing(p["name"]), p["name"]


def test_a_design_never_puts_markup_on_the_page():
    """Drawings are built as markup, so nothing a plan says may reach them. Names and reasons are set as text."""
    assert "innerHTML" not in (WEB / "plan.js").read_text() and "innerHTML" not in (WEB / "howto.js").read_text()
    assert ART.count("innerHTML") == 1


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_an_unknown_look_still_gets_a_plain_plant():
    run = """
global.window = {}; var html = [];
global.document = { createElement: function () { return { set innerHTML(v) { html.push(v); this.firstChild = { setAttribute: function () {} }; } }; } };
%s
[undefined, {}, { kind: "constructor", leaf: "<b>", flower: "<b>" }, { kind: "tree", flower: "pink", leaf: "green" }].forEach(window.YardVizArt.plant);
console.log(JSON.stringify(html));
""" % ART
    html = json.loads(subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout)
    assert html[0] == html[1] == html[2] != html[3] and "<b>" not in "".join(html)
