"""Real photos in the plan's plant lists (ADR-0068)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import plant_facts
import plants

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
PHOTOS = json.loads((ROOT / "scripts" / "plant_photos.json").read_text())
WITHOUT = {"blue-oat-grass", "iceberg-rose", "kent-beauty-oregano", "pine-muhly"}      # no good free photo found, so these keep the drawing
SCRIPT = (WEB / "plantphotos.js").read_text()


def test_every_plant_we_suggest_has_a_photo():
    wanted = {p["id"] for p in plants.catalog() if p["group"] != "K" and p["type"] != "lawn"}
    without = wanted - set(PHOTOS)
    assert without == WITHOUT
    assert set(PHOTOS) <= {p["id"] for p in plants.catalog()}


def test_the_files_the_list_and_the_script_agree():
    files = {p.stem for p in (WEB / "plants").glob("*.jpg")}
    listed = set(re.search(r'PLANTS = "([^"]*)"', SCRIPT).group(1).split())
    grounds = {f"ground-{g}" for g in re.search(r'GROUNDS = "([^"]*)"', SCRIPT).group(1).split()}
    assert listed == set(PHOTOS) and files == listed | grounds
    assert max(p.stat().st_size for p in (WEB / "plants").glob("*.jpg")) < 130_000      # a plan shows about ten of them on a phone


def test_every_photo_may_be_used_and_has_its_credit():
    page = (WEB / "photo-credits.html").read_text()
    for plant, p in PHOTOS.items():
        assert p["license"] in ("CC0", "CC BY") and p["by"].strip(), plant
        assert f'https://www.inaturalist.org/photos/{p["photo"]}"' in page, plant
    assert 'href="/photo-credits.html"' in (WEB / "plan.html").read_text()


def test_the_api_names_the_plant_for_its_photo():
    assert plant_facts.drawing("Western redbud")["id"] == "western-redbud"
    assert plant_facts.drawing("Some plant nobody listed") == {}


def test_the_photos_load_before_the_plan():
    html = (WEB / "plan.html").read_text()
    assert html.index("/plantphotos.js") < html.index("/plantmap.js") < html.index("/plan.js")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_no_photo_or_a_broken_one_gives_the_drawing():
    run = """
global.window = {};
global.document = { createElement: function () { return { on: {}, addEventListener: function (n, f) { this.on[n] = f; } }; } };
%s
var P = window.YardVizPhotos, draw = function () { return "drawing"; }, out = [];
var img = P.plant({ id: "western-redbud" }, draw); out.push(img.src);
img.parentNode = { replaceChild: function (a, b) { out.push(a, b === img); } }; img.on.error();
out.push(P.plant({}, draw), P.plant(undefined, draw), P.plant({ id: "../x" }, draw), P.ground("stepping", draw), P.ground("stone", draw).src);
out.push(P.some([{ look: {} }, {}]), P.some([{ look: { id: "toyon" } }]));
console.log(JSON.stringify(out));
""" % SCRIPT
    out = json.loads(subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout)
    assert out == ["/plants/western-redbud.jpg", "drawing", True, "drawing", "drawing", "drawing", "drawing", "/plants/ground-stone.jpg", False, True]
