"""v29.7 (ADR-0062): the planting map, drawn from the homeowner's own measurements."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import api
import passes
import plan
import quantities
from conftest import call
from test_api import sent  # noqa: F401  (a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401

WEB = Path(__file__).resolve().parents[1] / "web"
needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def node(code):
    out = subprocess.run(["node", "-e", "global.window = {};\n" + (WEB / "plantmap.js").read_text() + "\nvar M = window.YardVizMap;\n" + code],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_every_plant_has_its_own_spot_in_made_up_yards():
    """300 yards of every shape: each plant is inside a bed, clear of the house, the trees and its neighbors, and nearly all fit."""
    got = node("""
var s = 11, R = function (a, b) { s = (s * 16807) % 2147483647; return a + (b - a) * (s / 2147483647); };
var LIB = [["tree", 15, 15], ["shrub", 5, 8], ["shrub", 4, 5], ["grass", 4, 4], ["perennial", 2, 3], ["groundcover", 1, 6], ["perennial", 2, 2], ["succulent", 2, 3]];
var yards = 0, asked = 0, placed = 0, bad = [];
for (var n = 0; n < 300; n += 1) {
  var W = Math.round(R(24, 80)), D = Math.round(R(10, 35)), side = ["left", "right", "none"][Math.floor(R(0, 3))], dw = Math.min(W - 8, Math.round(R(9, 20)));
  var lo = side === "left" ? dw : 0, hi = side === "right" ? W - dw : W;
  var m = { width: W, depth: D, drive: { side: side, width: dw }, walk: { on: R(0, 1) > 0.4, left: Math.round(R(lo, hi - 4)), width: 4 },
            lawn: { width: R(0, 1) > 0.6 ? Math.round(R(4, (hi - lo) / 2)) : 0 }, spots: R(0, 1) > 0.5 ? [{ x: Math.round(R(lo, hi)), y: Math.round(R(2, D)), w: 4 }] : [] };
  if (M.problem(m)) { continue; }
  var y = M.yard(m), from = Math.floor(R(0, 4)), rows = LIB.slice(from, from + 5).map(function (l) {
    return { quantity: l[0] === "tree" ? 1 : 3 + Math.floor(R(0, 6)), mature_width_ft: l[2], look: { kind: l[0], height: l[1] }, container: "1 gallon", where: "main bed" }; });
  var small = rows.filter(function (p) { return p.look.kind !== "tree"; }), area = small.reduce(function (a, p) { return a + p.quantity * Math.PI * p.mature_width_ft * p.mature_width_ft / 4; }, 0);
  small.forEach(function (p) { p.quantity = Math.max(1, Math.round(p.quantity * 0.7 * y.sqft / area)); });
  var out = M.place(y, rows); yards += 1; placed += out.placed.length; rows.forEach(function (p) { asked += p.quantity; });
  out.placed.forEach(function (q, i) {
    var b = y.beds[q.bed];
    if (q.x < b.x || q.x > b.x + b.w || q.y > y.D) { bad.push("outside a bed"); }
    if (!q.tree && q.y < q.w / 2 - 0.001) { bad.push("into the house"); }
    y.spots.forEach(function (s) { if (Math.hypot(s.x - q.x, s.y - q.y) < s.w / 2) { bad.push("on something that stays"); } });
    out.placed.slice(i + 1).forEach(function (z) {
      var d = Math.hypot(z.x - q.x, z.y - q.y);
      if (z.tree === q.tree ? d < (z.w + q.w) / 2 * 0.85 - 0.001 : d < 1.5) { bad.push("too close"); }
    });
  });
}
console.log(JSON.stringify({ yards: yards, asked: asked, placed: placed, bad: bad }));""")
    assert got["bad"] == [] and got["yards"] > 200
    assert got["placed"] > 0.98 * got["asked"]


@needs_node
def test_the_beds_are_what_is_left_of_the_yard():
    m = '{ width: 60, depth: 24, drive: { side: "left", width: 18 }, walk: { on: true, left: 38, width: 4 }, lawn: { width: 8 }, spots: [] }'
    y = node(f"console.log(JSON.stringify(M.yard({m})));")
    assert [(b["x"], b["w"]) for b in y["beds"]] == [(18, 20), (42, 10)] and y["sqft"] == 720
    assert y["lawn"] == {"x": 52, "w": 8}


@needs_node
def test_measurements_that_cannot_be_right_are_explained():
    good = {"width": 50, "depth": 20, "drive": {"side": "left", "width": 16}, "walk": {"on": False, "left": 0, "width": 0}, "lawn": {"width": 0}, "spots": []}
    said = node("console.log(JSON.stringify(%s.map(M.problem)));" % json.dumps([
        good, {**good, "width": None}, {**good, "depth": 500}, {**good, "drive": {"side": "left", "width": 49}},
        {**good, "walk": {"on": True, "left": 48, "width": 4}}, {**good, "lawn": {"width": 34}}, {**good, "spots": [{"x": 90, "y": 3, "w": 4}]}]))
    assert said[0] == "" and all(said[1:]) and len(set(said)) == 7


@needs_node
def test_the_sample_map_has_every_plant_on_its_list():
    p = json.loads((WEB / "examples/sample-plan.json").read_text())
    out = node(f"var p = {json.dumps(p)}, y = M.yard(p.yard); console.log(JSON.stringify({{ sqft: y.sqft, short: M.place(y, p.shopping.plants, M.fromPicture(y, p.shopping.plants, p.seen)).short }}));")
    assert out["sqft"] - quantities.FEATURE_SQFT["patio_seating"] == p["shopping"]["bed_sqft"] and not any(out["short"].values())


@needs_node
def test_every_kind_of_plant_has_a_drawing_and_nothing_else_gets_in():
    run = (WEB / "plantpics.js").read_text() + """
var P = window.YardVizPics, out = {};
["tree", "shrub", "groundcover", "perennial", "annual", "grass", "succulent"].forEach(function (k) { out[k] = P.plant({ kind: k, leaf: "gray", flower: "purple" }, "a"); });
out.odd = P.plant({ kind: "constructor", leaf: "<b>", flower: "<b>" }, "<b>"); out.none = P.plant(undefined, "a"); out.again = P.plant({ kind: "tree", leaf: "gray", flower: "purple" }, "a");
console.log(JSON.stringify(out));"""
    got = node(run)
    assert len({v["markup"] for v in got.values()}) == 8 and got["again"] == got["tree"]        # the same plant always looks the same
    for name, v in got.items():
        assert "NaN" not in v["markup"] and "undefined" not in v["markup"] and "<b>" not in v["markup"] and v["height"] > 0, name


def test_quantities_follow_the_measured_beds():
    shop = {"plants": [{"name": "Cleveland sage", "quantity": 5, "container": "1 gallon", "mature_width_ft": 5}],
            "materials": [{"item": "Bark mulch, 3 inches", "quantity": 1, "unit": "cubic yards"}]}
    prefs = {"sqft": 700, "lawn": "replace_all", "change": "makeover", "features": []}
    small, large = (quantities.sized(shop, prefs, beds=n) for n in (200, 800))
    assert (small["bed_sqft"], large["bed_sqft"]) == (200, 800)
    assert large["plants"][0]["quantity"] == pytest.approx(4 * small["plants"][0]["quantity"], abs=2)
    assert large["materials"][0]["quantity"] == 7.5
    assert quantities.sized(shop, prefs)["bed_sqft"] == quantities.bed_sqft(prefs)


def test_the_free_plants_row_follows_the_tape_measure_too():
    prefs = {"sqft": 700, "lawn": "replace_all", "change": "makeover", "features": []}
    shop = {"plants": [{"name": n, "quantity": 5, "container": "1 gallon"} for n in ("Cleveland sage", "Deer grass")], "materials": [],
            "preview": {"name": "Cleveland sage", "quantity": 10, "container": "1 gallon"}}
    usual = quantities.bed_sqft(prefs)
    row = lambda beds: next(p["quantity"] for p in quantities.sized(shop, prefs, beds=beds)["plants"] if p["name"] == "Cleveland sage")
    assert (row(None), row(usual), row(2 * usual)) == (10, 10, 20)


def test_the_plan_page_can_ask_for_the_measured_beds(sent, model):
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    ask = lambda query: json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query=query)["body"])
    usual, measured = ask(None), ask({"beds": "3000"})
    assert measured["shopping"]["bed_sqft"] == 3000 != usual["shopping"]["bed_sqft"]
    assert measured["estimate"]["low"] > usual["estimate"]["low"] and measured["rebate"]["grass_sqft"] > usual["rebate"]["grass_sqft"]      # ADR-0066
    for p, w in zip(measured["shopping"]["plants"], measured["rebate"]["worksheet"]):
        assert p["quantity"] == w["quantity"]
    assert ask({"beds": "lots"})["shopping"] == usual["shopping"]                    # and nothing about it was saved


def test_only_a_sensible_bed_size_is_used():
    assert plan.measured_beds("640") == 640
    for text in (None, "", "0", "19", "20001", "-50", "6e2", "640.5", "1; drop", "²²²"):
        assert plan.measured_beds(text) is None, text


def test_the_map_says_what_it_is():
    js = (WEB / "plantmap.js").read_text()
    assert "not a survey or a construction plan" in js and "innerHTML" not in js
    pics = (WEB / "plantpics.js").read_text()
    assert pics.count("innerHTML") == 1
    assert "missing(p)" in (WEB / "plan.js").read_text()
