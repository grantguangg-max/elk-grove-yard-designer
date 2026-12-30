"""v29.9 (ADR-0062): the planting map follows the design picture, and opens on the plants on a phone."""
import json

import api
import gemini
import map_spots
import passes
from common import table
from conftest import call
from test_api import sent  # noqa: F401  (a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401
from test_v297 import WEB, needs_node, node

# The sample plan until December 29, 2026: a driveway on the left and a strip by the street, which the example home doesn't have.
SAMPLE = json.loads((WEB.parent / "tests/data/yard_with_strip.json").read_text())


@needs_node
def test_a_narrow_screen_opens_where_most_plants_are():
    got = node("""
var right = [300, 340, 400, 460, 520, 590], left = [20, 60, 90, 120, 600];
console.log(JSON.stringify([M.start(right, 340, 620), M.start(left, 340, 620), M.start([], 340, 620), M.start([610], 340, 620)]));""")
    assert 250 < got[0] <= 280      # the driveway on the left is out of view
    assert got[1] == 0              # a driveway on the right: stay at the left edge
    assert got[2] == 0 and got[3] == 280      # never past the end


@needs_node
def test_a_map_matches_its_picture():
    """In the picture: the walk right of the driveway, sage and deer grass beside it, the redbud to the right, creeping sage by the street."""
    out = node(f"var p = {json.dumps(SAMPLE)}, y = M.yard(p.yard), s = M.fromPicture(y, p.shopping.plants, p.seen);"
               "console.log(JSON.stringify({ y: y, out: M.place(y, p.shopping.plants, s), seen: s }));")
    at = lambda i: [q for q in out["out"]["placed"] if q["key"] == i and q.get("shown")]
    walk = next(v for v in out["y"]["paving"] if v["name"] == "Walk")
    creeping, sage, _, redbud, fuchsia = (at(i) for i in range(5))
    assert walk["x"] - 18 <= 3 and not any(out["out"]["short"].values())
    assert sum(q["y"] > out["y"]["D"] for q in creeping) == 2
    assert walk["x"] + walk["w"] < sage[0]["x"] < redbud[0]["x"] < fuchsia[0]["x"]
    for i, spots in enumerate(out["seen"]["spots"]):
        for q in at(i):
            assert min(((q["x"] - s["x"]) ** 2 + (q["y"] - s["y"]) ** 2) ** 0.5 for s in spots) < 4


@needs_node
def test_pictures_of_every_shape_keep_the_spacing_rules():
    """Boxes anywhere, also nonsense: every plant still stands in a bed at its distance, and strips only get low ones."""
    got = node("""
var s = 5, R = function (a, b) { s = (s * 16807) % 2147483647; return a + (b - a) * (s / 2147483647); }, bad = [], asked = 0, placed = 0, read = 0;
var LIB = [["tree", 15, 14], ["shrub", 5, 6], ["shrub", 4, 5], ["grass", 4, 4], ["groundcover", 1, 6], ["perennial", 2, 2]];
for (var n = 0; n < 150; n += 1) {
  var side = ["left", "right", "none"][Math.floor(R(0, 3))], W = Math.round(R(34, 70)), D = Math.round(R(12, 32)), st = R(0, 1) > 0.5 ? Math.round(R(2, 8)) : 0;
  var m = { width: W, depth: D, drive: { side: side, width: 16 }, walk: { on: true, left: Math.round(side === "left" ? R(17, W - 6) : side === "right" ? R(1, W - 22) : R(1, W - 6)), width: 4 }, lawn: { width: 0 }, strip: { depth: st }, spots: [] };
  if (M.problem(m)) { bad.push(M.problem(m)); continue; }
  var y = M.yard(m), rows = LIB.map(function (l, i) { return { name: "p" + i, quantity: l[0] === "tree" ? 1 : 4, mature_width_ft: l[2], look: { kind: l[0], height: l[1] }, container: "1 gallon", where: "bed" }; });
  var area = 0; rows.slice(1).forEach(function (p) { area += 4 * Math.PI * p.mature_width_ft * p.mature_width_ft / 4; });
  rows.slice(1).forEach(function (p) { p.quantity = Math.max(1, Math.round(4 * 0.7 * y.sqft / area)); });
  var things = [{ kind: "garage_door", box: [420, 200, 560, 450] }, { kind: "front_door", box: [400, 520, 550, 570] }, { kind: "sidewalk", box: [690, 0, 735, 1000] }, { kind: "curb", box: [840, 0, 880, 1000] }];
  for (var k = 0; k < 12; k += 1) { var top = R(100, 900), left = R(0, 950); things.push({ kind: "plant", name: "p" + Math.floor(R(0, 6)), box: [top, left, top + R(5, 100), left + R(5, 300)].map(Math.round) }); }
  var seen = M.fromPicture(y, rows, { size: [1126, 844], things: things }), out = M.place(y, rows, seen);
  read += seen ? 1 : 0; rows.forEach(function (p) { asked += p.quantity; }); placed += out.placed.length;
  out.placed.forEach(function (q, i) {
    var b = y.beds[q.bed];
    if (!(q.x >= b.x && q.x <= b.x + b.w && q.y >= b.y && q.y <= b.y + b.h)) { bad.push("outside a bed"); }
    if (b.strip && (q.tree || rows[q.key].look.height > 3)) { bad.push("too tall by the street"); }
    out.placed.slice(i + 1).forEach(function (z) { var d = Math.hypot(z.x - q.x, z.y - q.y); if (z.tree === q.tree ? d < (z.w + q.w) / 2 * 0.85 - 0.001 : d < 1.5) { bad.push("too close"); } });
  });
}
console.log(JSON.stringify({ bad: bad, asked: asked, placed: placed, read: read }));""")
    assert got["bad"] == [] and got["read"] == 150
    assert got["placed"] > 0.95 * got["asked"], got


@needs_node
def test_a_picture_that_says_too_little_changes_nothing():
    p = json.dumps(SAMPLE)
    none = node(f"""var p = {p}, y = M.yard(p.yard), no = [null, undefined, {{}}, {{ size: [1126, 844], things: [] }}, {{ size: [0, 0], things: p.seen.things }},
      {{ size: [1126, 844], things: p.seen.things.filter(function (t) {{ return t.kind !== "sidewalk"; }}) }}, {{ size: [1126, 844], things: [null, {{ box: "x" }}] }}];
      console.log(JSON.stringify(no.map(function (s) {{ return M.fromPicture(y, p.shopping.plants, s); }})));""")
    assert none[:5] == [None] * 5 and none[6] is None
    # Plants can hide the sidewalk: a usual phone lens stands in, and the spots come out close to the same
    seen = node(f"var p = {p}, y = M.yard(p.yard); console.log(JSON.stringify(M.fromPicture(y, p.shopping.plants, p.seen)));")
    for a, b in zip(seen["spots"], none[5]["spots"]):
        for s, t in zip(a, b):
            assert abs(s["x"] - t["x"]) < 1.5 and (s.get("strip") or abs(s["y"] - t["y"]) < 2)


@needs_node
def test_the_strip_by_the_street_counts_as_bed_without_the_driveway():
    m = {**SAMPLE["yard"], "spots": []}
    y = node(f"console.log(JSON.stringify(M.yard({json.dumps(m)})));")
    strip = y["beds"][-1]
    assert strip["strip"] and (strip["x"], strip["w"], strip["h"]) == (18, 30, 3) and strip["y"] == 25
    said = node("console.log(JSON.stringify(%s.map(M.problem)));" % json.dumps([m, {**m, "strip": {"depth": 0.5}}, {**m, "strip": {"depth": 50}}, {k: v for k, v in m.items() if k != "strip"}]))
    assert said[0] == said[3] == "" and said[1] and said[2]          # measurements saved before v29.9 have no strip


def _map(things, plants, measured=None, extra=""):
    m = measured or {"width": 48, "depth": 26, "drive": {"side": "right", "width": 17}, "walk": {"on": True, "left": 20, "width": 4}, "lawn": {"width": 0}, "strip": {"depth": 0}, "spots": []}
    doors = [["garage_door", [389, 594, 574, 878]], ["walk", [555, 396, 629, 508]]]
    seen = {"size": [1126, 844], "things": [{"kind": t[0], "box": t[1], **(t[2] if len(t) > 2 else {})} for t in (doors[:1] if any(t[0] == "walk" for t in things) else doors) + things]}
    return node(f"var y = M.yard({json.dumps(m)}), plants = {json.dumps(plants)}, s = M.fromPicture(y, plants, {json.dumps(seen)}); {extra}"
                "y.spots = y.spots.concat(s.built); console.log(JSON.stringify({ s: s, out: M.place(y, plants, s) }));")


SHRUB = {"name": "Sage", "quantity": 3, "mature_width_ft": 5, "look": {"kind": "shrub", "height": 4}, "container": "1 gallon", "where": ""}


@needs_node
def test_old_shrubs_and_boxes_past_the_driveway_are_left_out():
    walk = ["sidewalk", [807, 0, 999, 993]]
    ok, tall, beyond = ([["plant", b, {"name": "Sage"}]] for b in ([600, 100, 680, 200], [300, 100, 590, 200], [600, 900, 680, 990]))
    assert [len(_map([walk, *t], [SHRUB])["s"]["spots"][0]) for t in (ok, tall, beyond)] == [1, 0, 0]


@needs_node
def test_a_slanting_sidewalk_is_followed():
    box = ["plant", [640, 0, 720, 100], {"name": "Sage"}]
    flat = _map([["sidewalk", [807, 0, 999, 1000]], box], [SHRUB])["s"]["spots"][0][0]
    slant = _map([["sidewalk", [730, 0, 999, 1000], {"ends": [730, 830]}], box], [SHRUB])["s"]["spots"][0][0]
    assert slant["y"] > flat["y"] + 1


@needs_node
def test_a_fountain_and_a_wall_take_ground():
    got = _map([["sidewalk", [807, 0, 999, 1000]], ["fountain", [590, 200, 680, 290]], ["seat_wall", [690, 100, 740, 240]]], [{**SHRUB, "quantity": 8}])
    built = {b["kind"]: b for b in got["s"]["built"]}
    assert set(built) == {"fountain", "seat_wall"} and 2 <= built["fountain"]["w"] <= 6
    for q in got["out"]["placed"]:
        for b in built.values():
            half = b.get("half", 0)
            assert not (0 < q["y"] - b["y"] < 3 and abs(q["x"] - b["x"]) < half + b["w"] / 2)       # a 4 ft shrub in front would hide it
            assert ((q["x"] - min(max(q["x"], b["x"] - half), b["x"] + half)) ** 2 + (q["y"] - b["y"]) ** 2) ** 0.5 >= b["w"] / 2


@needs_node
def test_nothing_is_built_across_the_walk_and_a_side_branch_moves_nothing():
    """From the second test on real designs: the walk's box had the branch to the driveway in it, and a wall stood across the walk."""
    things = [["sidewalk", [805, 0, 999, 992], {"ends": [880, 802]}], ["seat_wall", [669, 463, 792, 802]], ["fountain", [519, 307, 673, 392]]]
    plain = _map(things, [SHRUB])["s"]["built"]
    branch = _map([["walk", [556, 396, 629, 642]], *things], [SHRUB])["s"]["built"]
    for built in (plain, branch):
        assert len(built) == 2
        for b in built:
            half = b["w"] / 2 + b.get("half", 0)
            assert b["x"] + half <= 20.01 or 23.99 <= b["x"] - half and b["x"] + half <= 31.01
    assert all(abs(a["x"] - b["x"]) < 1 for a, b in zip(plain, branch))
    assert next(b for b in plain if b["kind"] == "fountain")["x"] < 20


@needs_node
def test_a_low_drift_that_runs_back_is_kept_and_an_unseen_plant_goes_to_the_back():
    poppy = {**SHRUB, "name": "Poppy", "quantity": 6, "mature_width_ft": 1, "look": {"kind": "perennial", "height": 1}}
    got = _map([["sidewalk", [807, 0, 999, 1000]], ["plant", [560, 100, 680, 240], {"name": "Poppy"}], ["plant", [640, 260, 740, 340], {"name": "Sage"}]],
               [poppy, SHRUB, {**SHRUB, "name": "Unseen", "quantity": 1}])
    assert got["s"]["spots"][0] and got["s"]["spots"][2] == []
    assert next(q for q in got["out"]["placed"] if q["key"] == 2)["y"] < 8


def test_the_question_says_how_a_plant_looks_and_answers_may_repeat_it():
    asked = map_spots.question(["Toyon", "Odd plant"])
    assert "Toyon (a " in asked and "Odd plant." in asked
    box = [100, 200, 300, 400]
    raw = [{"kind": "plant", "name": "Toyon (a dark-leaved shrub)", "box_2d": box}, {"kind": "sidewalk", "box_2d": [600, 0, 800, 1000], "ends": [610, 700]},
           {"kind": "sidewalk", "box_2d": [600, 0, 800, 1000], "ends": [10, 700]}]
    assert map_spots.clean(raw, ["Toyon"]) == [{"kind": "plant", "box": box, "name": "Toyon"}, {"kind": "sidewalk", "box": [600, 0, 800, 1000], "ends": [610, 700]},
                                               {"kind": "sidewalk", "box": [600, 0, 800, 1000]}]


def test_only_sound_boxes_of_this_designs_plants_are_kept():
    box = [100, 200, 300, 400]
    raw = [{"kind": "plant", "name": "deer GRASS ", "box_2d": box}, {"kind": "plant", "name": "Palm", "box_2d": box}, {"kind": "car", "box_2d": box},
           {"kind": "walk", "box_2d": [1, 2, 3]}, {"kind": "walk", "box_2d": [-50, 0, 2000, 900]}, {"kind": "curb", "box_2d": [500, 0, 400, 900]}, "x", {"kind": "walk", "box_2d": ["a", 1, 2, 3]}]
    assert map_spots.clean(raw, ["Deer grass"]) == [{"kind": "plant", "box": box, "name": "Deer grass"}, {"kind": "walk", "box": [0, 0, 1000, 900]}]
    assert map_spots.clean({"no": "list"}, ["Deer grass"]) == []


def _plan_page(sent, monkeypatch, answer):
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    table().update_item(Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET image_size = :s", ExpressionAttributeValues={":s": [1126, 844]})
    asked = []

    def look(jpeg, **kw):
        asked.append(kw["prompt"])
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(gemini, "segment_yard", look)
    monkeypatch.setattr(api, "_shrink", lambda jpeg: jpeg)
    monkeypatch.setattr(map_spots, "client", lambda *a: type("S3", (), {"get_object": lambda self, **kw: {"Body": type("B", (), {"read": lambda b: b"x"})()}})())
    ask = lambda query: json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query=query)["body"])
    return ask, asked


def test_the_picture_is_looked_at_once_and_only_for_a_measured_yard(sent, model, monkeypatch):
    ask, asked = _plan_page(sent, monkeypatch, [{"kind": "plant", "name": "Manzanita", "box_2d": [500, 100, 600, 200]}])
    assert ask(None)["seen"] is None and not asked            # no measurements, no map, no cost
    first = ask({"beds": "600"})
    assert first["seen"] == {"size": [1126, 844], "things": [{"kind": "plant", "box": [500, 100, 600, 200], "name": "Manzanita"}]}
    assert ask({"beds": "900"})["seen"] == first["seen"] and len(asked) == 1 and "Manzanita" in asked[0]


def test_the_plan_opens_when_the_picture_cannot_be_read(sent, model, monkeypatch):
    ask, asked = _plan_page(sent, monkeypatch, gemini.GeminiTransient("busy"))
    ask(None)
    page = ask({"beds": "600"})
    assert page["seen"] is None and page["shopping"]["bed_sqft"] == 600 and len(asked) == 1


def test_looks_have_a_daily_limit(sent, model, monkeypatch):
    monkeypatch.setenv("DAILY_MAP_LOOKS_TOTAL", "0")
    ask, asked = _plan_page(sent, monkeypatch, [])
    ask(None)
    assert ask({"beds": "600"})["seen"] is None and not asked
