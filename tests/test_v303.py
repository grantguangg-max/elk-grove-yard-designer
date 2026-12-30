"""v30.3 (ADR-0062): the planting map is easy to find, and a plan without one says why."""
import json

import api
import passes
import plan
import quantities
from conftest import call
from test_api import sent  # noqa: F401  (a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401
from test_v297 import WEB, needs_node, node


def test_the_design_page_and_the_plan_link_to_the_map():
    design, page, script = ((WEB / f).read_text() for f in ("design.js", "design.html", "plan.js"))
    assert '"/plan.html#d=" + d.id + "&map"' in design and 'id="rp-map"' in page
    assert "(&map|&pack)?" in script and 'id="pl-to-map"' in (WEB / "plan.html").read_text()
    assert 'id="pl-map" hidden' not in (WEB / "plan.html").read_text()


@needs_node
def test_a_plan_without_a_map_says_why():
    got = node("""var L = { plants: [{ name: "Sage" }] };
console.log(JSON.stringify([{ prefs: { area: "front" }, shopping: L }, { prefs: { area: "back" }, shopping: L }, { prefs: {}, shopping: L }, { prefs: { area: "front" }, shopping: { plants: [] } }, { prefs: { area: "other", photo_area: "front" }, shopping: L }, { prefs: { area: "other", photo_area: "back" }, shopping: L }].map(M.missing)));""")
    assert got[0] == "" and "front yards" in got[1] and "front yards" in got[2] and "no new plants" in got[3] and got[4] == "" and "front yards" in got[5]


def test_a_front_yard_with_its_own_name_is_a_front_yard():
    assert plan.is_front({"area": "front"}) and plan.is_front({"area": "other", "photo_area": "front"})
    assert not plan.is_front({"area": "other"}) and not plan.is_front({"area": "back"}) and not plan.is_front({})


def test_the_top_bar_does_not_cover_the_maps_heading():
    assert "#pl-map { scroll-margin-top: 92px; }" in (WEB / "styles.css").read_text()


def test_what_fits_only_lowers_the_list():
    assert plan.fitted("4-6.2-0") == {4: 6, 2: 0}
    for text in (None, "", "4", "4-", "a-1", "4-6;", "4-6.", "1-9999", "²-1", "1-1." * 60 + "1-1"):
        assert plan.fitted(text) == {}, text
    shop = {"plants": [{"name": n, "botanical_name": "", "quantity": 5, "container": "1 gallon", "mature_width_ft": w} for n, w in (("Aa", 6), ("Bb", 4), ("Cc", 3))],
            "tips": ["Buy 3 extra small plants"], "materials": []}
    prefs = {"sqft": 700, "lawn": "replace_all", "change": "makeover", "features": []}
    full = quantities.sized(shop, prefs, (), 600)["plants"]
    got = quantities.sized(shop, prefs, (), 600, {0: full[0]["quantity"] - 1, 1: 0, 2: 999, 9: 1})
    assert [(p["name"], p["quantity"]) for p in got["plants"]] == [("Aa", full[0]["quantity"] - 1), ("Cc", full[2]["quantity"])]
    assert got["no_room"] == ["Bb"] and got["plants"][0]["by_size"] == full[0]["quantity"] and "by_size" not in got["plants"][1]


def test_the_plan_uses_what_fits_everywhere_without_another_look(sent, model, monkeypatch):
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    looks = []
    monkeypatch.setattr(api, "_with_map_spots", lambda design, user: looks.append(1) or design)
    ask = lambda query: json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query=query)["body"])
    full = ask({"beds": "900"})
    n = full["shopping"]["plants"][0]["quantity"]
    less = ask({"beds": "900", "fit": f"0-{n - 1}"})
    assert n > 1 and less["shopping"]["plants"][0]["quantity"] == n - 1 == less["rebate"]["worksheet"][0]["quantity"]
    assert len(looks) == 1 and less["estimate"] == full["estimate"]
    assert ask({"fit": "0-1"})["shopping"]["plants"] == ask(None)["shopping"]["plants"]      # only for measured beds


@needs_node
def test_a_list_cut_to_what_fits_fits():
    got = node("""
var s = 7, R = function (a, b) { s = (s * 16807) % 2147483647; return a + (b - a) * (s / 2147483647); }, cut = 0, left = 0;
for (var n = 0; n < 60; n += 1) {
  var W = Math.round(R(30, 60)), m = { width: W, depth: Math.round(R(10, 28)), drive: { side: "right", width: 16 }, walk: { on: true, left: Math.round(R(1, W - 21)), width: 4 }, lawn: { width: 0 }, strip: { depth: 0 }, spots: [] };
  if (M.problem(m)) { continue; }
  var y = M.yard(m), rows = [6, 6, 4, 3, 2].map(function (w, i) { return { name: "p" + i, quantity: Math.max(1, Math.round(0.95 * y.sqft / 5 / (w * w * 0.785))), mature_width_ft: w, look: { kind: "shrub", height: w > 4 ? 5 : 2 }, container: "1 gallon", where: "" }; });
  var a = M.place(y, rows, null).short, any = false;
  rows.forEach(function (r, i) { if (a[i] > 0) { any = true; r.quantity -= a[i]; } });
  if (any) { cut += 1; var b = M.place(y, rows, null).short; if (rows.some(function (r, i) { return b[i] > 0; })) { left += 1; } }
}
console.log(JSON.stringify([cut, left]));""")
    assert got[0] > 5 and got[1] == 0, got


@needs_node
def test_wrong_measurements_get_a_direct_message():
    got = node("""
var m = function (o) { return Object.assign({ width: 48, depth: 20, drive: { side: "left", width: 18 }, walk: { on: false }, lawn: { width: 0 }, strip: { depth: 0 }, spots: [] }, o); };
console.log(JSON.stringify([m({}), m({ width: NaN }), m({ width: 5 }), m({ drive: { side: "left", width: 60 } }), m({ drive: { side: "left", width: 46 } }), m({ drive: { side: "left", width: 3 } }), m({ drive: { side: "left", width: NaN } }), m({ walk: { on: true, left: NaN, width: 4 } }), m({ walk: { on: true, left: 47, width: 4 } })].map(M.problem)));""")
    assert got[0] == "" and got[1] == "Type your yard's width, in feet." and "between 10 and 200" in got[2]
    assert "driveway (60 ft) is as wide as the yard (48 ft)" in got[3] and "less than 3 ft" in got[4] and "at least 6 ft" in got[5]
    assert "driveway's width" in got[6] and "left edge of the yard to the walk" in got[7] and "doesn't fit" in got[8]
