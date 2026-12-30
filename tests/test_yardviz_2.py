"""YardViz 2.0: plants as they grow (ADR-0072), the rebate pack (ADR-0073), the phone guide (ADR-0074) and the test copy (ADR-0075)."""
import json
import re
import subprocess
import sys

import boto3
import passes
import pytest
from conftest import BUCKET, REGION, call
from test_api import sent, sign_in  # noqa: F401  (sent is a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401
from test_v297 import WEB, needs_node, node

import api
import map_spots
import plan

ROOT = WEB.parent
YARD = {"width": 41, "depth": 20.5, "drive": {"side": "right", "width": 17}, "walk": {"on": True, "left": 15, "width": 3.5},
        "lawn": {"width": 0}, "strip": {"depth": 0}, "spots": [{"x": 2.5, "y": 2.5, "w": 4.5, "kind": "shrub"}], "at": 1000}


def keep(cookies, design_id, yard):
    return call(api, "POST /api/designs/{id}/yard", yard, cookies=cookies, path={"id": design_id})


def test_measurements_are_kept_with_the_design_and_the_newest_wins(sent, model, monkeypatch):
    monkeypatch.setattr(map_spots, "look", lambda design, *a: design)
    cookies, design_id = _design(sent)
    assert keep(cookies, design_id, YARD)["statusCode"] == 400          # it comes with the Pass
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)

    def saved():
        return json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id})["body"])["yard"]
    assert saved() is None
    assert keep(cookies, design_id, {**YARD, "note": "my address"})["statusCode"] == 200
    assert saved() == YARD                                               # nothing else is stored
    keep(cookies, design_id, {**YARD, "width": 50, "at": 999})
    assert saved()["width"] == 41
    keep(cookies, design_id, {**YARD, "width": 50, "at": 1001})
    assert saved()["width"] == 50


def test_only_the_owner_can_keep_measurements(sent, model):
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    other = sign_in(sent, "neighbor@example.com")
    passes.grant(user_pk=email_id("neighbor@example.com"), pass_days=30)
    assert keep(other, design_id, YARD)["statusCode"] == 400
    assert keep([], design_id, YARD)["statusCode"] == 401


@pytest.mark.parametrize("wrong", [{"width": "41"}, {"width": True}, {"width": 5}, {"depth": None}, {"drive": {"side": "up"}}, {"drive": 3}, {"walk": "x"},
                                   {"spots": [{"x": 1}]}, {"spots": [YARD["spots"][0]] * 9}, {"spots": "x"}, {"at": -1}, {"width": float("nan")}])
def test_wrong_measurements_are_refused(wrong):
    with pytest.raises((ValueError, TypeError)):
        plan.clean_yard({**YARD, **wrong})


@needs_node
def test_plants_grow_up_to_their_full_width_and_never_shrink():
    got = node("""
var out = [], kinds = ["tree", "shrub", "grass", "perennial", "groundcover", "succulent", "vine", ""], pots = ["4-inch", "1 gallon", "5 gallon", "15 gallon", "24-inch box", "flat", "odd"];
kinds.forEach(function (k) { pots.forEach(function (c) { [0.5, 1, 3, 6, 15, 30].forEach(function (w) {
  var pl = { mature_width_ft: w, container: c, look: k ? { kind: k } : {} }, s = ["day", "1", "3", "full"].map(function (t) { return M.grown(pl, t); });
  if (s[0] <= 0 || s[0] > s[1] || s[1] > s[2] || s[2] > s[3] || s[3] !== w) { out.push([k, c, w, s]); } }); }); });
console.log(JSON.stringify([out, M.grown({ mature_width_ft: 12, container: "15 gallon", look: { kind: "tree" } }, "3") < 6, M.grown({ mature_width_ft: 3, container: "1 gallon", look: { kind: "perennial" } }, "3")]));""")
    assert got == [[], True, 3]


GUIDE = "var S = %s; var L = M.layout(S.yard, S), G; eval(require('fs').readFileSync(%s, 'utf8')); G = window.YardVizGuide;\n"


def guide(code):
    return node(GUIDE % ((WEB / "examples/sample-plan.json").read_text(), json.dumps(str(WEB / "plant.js"))) + code)


@needs_node
def test_the_guide_has_every_spot_of_the_dig_plan_once_the_big_ones_first():
    got = guide("""var o = G.order(L.out.placed);
console.log(JSON.stringify([o.length, new Set(o.map(G.id)).size, o[0].tree, o.slice(1).every(function (q, i) { return i === 0 || o[i].w >= q.w; }), L.out.placed.length,
  o.map(function (q, i) { var n = G.neighbor(o, i); return !n || n.n < i; }).every(Boolean)]));""")
    assert got == [17, 17, True, True, 17, True]


@needs_node
def test_distances_read_like_a_tape_measure():
    assert guide('console.log(JSON.stringify([6.5, 6, 0.5, 5.99, 0, 21.25].map(G.tape)));') == ["6 ft 6 in", "6 ft", "6 in", "6 ft", "0 in", "21 ft 3 in"]


@needs_node
def test_the_newer_copy_of_the_measurements_wins():
    got = node("""
var box = {}, sentTo = []; global.localStorage = { getItem: function (k) { return box[k] || null; }, setItem: function (k, v) { box[k] = v; } };
global.fetch = function (u, o) { sentTo.push(JSON.parse(o.body).width); return Promise.resolve({ ok: true }); };
var y = %s, d = "a", with_ = function (w, at) { var c = JSON.parse(JSON.stringify(y)); c.width = w; c.at = at; return c; }, out = [];
out.push(M.adopt(d, null), M.saved(d));                              // nothing anywhere
out.push(M.adopt(d, with_(41, 5)), M.saved(d).width);                // a new phone takes the account's
out.push(M.adopt(d, with_(60, 5)), M.saved(d).width);                // the same age: no reload loop
box["yv_yard_a"] = JSON.stringify(with_(50, 9)); out.push(M.adopt(d, with_(41, 5)), M.saved(d).width, sentTo.slice());   // this browser's is newer
out.push(M.adopt(d, { width: 41 })); console.log(JSON.stringify(out));""" .replace("%s", json.dumps(YARD)))
    assert got[:9] == [False, None, True, 41, False, 41, False, 50, [50]]


def test_the_pack_asks_for_no_personal_details_and_promises_nothing():
    pack = (WEB / "pack.js").read_text()
    assert "input" not in pack and "The City decides who qualifies" in pack and "Draft for a City of Sacramento" in pack
    assert "Keep the grass until the City approves" in pack and "guarantee" not in pack.lower()
    html = (WEB / "plan.html").read_text()
    assert html.index("/pack.js") < html.index("/plan.js") and 'id="pl-pack"' in html


@needs_node
def test_what_to_fix_comes_first():
    got = json.loads(subprocess.run(["node", "-e", "global.window = {};" + (WEB / "pack.js").read_text() + """
var t = window.YardVizPack.todo, p = { rebate: { checks: [{ ok: true, label: "A", detail: "a" }, { ok: false, label: "B", detail: "b" }] } };
console.log(JSON.stringify([t(p, { layout: {} }), t(p, { layout: null }).length, t(p, { layout: null, why: "back yard" })[0]]));"""], capture_output=True, text=True, check=True).stdout)
    assert got[0] == ["B. b"] and got[1] == 2 and "front yards only" in got[2]


def test_every_list_of_the_pass_names_the_phone_guide():
    for name in ("index", "design", "pass", "terms"):
        assert "phone guide" in (WEB / f"{name}.html").read_text(), name
    assert "Yard measurements" in (WEB / "privacy.html").read_text()


def test_the_test_copy_shares_nothing_with_the_live_site():
    code = (ROOT / "infra/stacks/preview_stack.py").read_text()
    assert "distribution_paths" not in code, "refreshing the cache needs a permission over every site in the account"
    for word in ("ses", "sqs", "bedrock", "rekognition", "gemini", "stripe", "route53", "cognito"):
        assert not re.search(rf"\b{word}\b", code.split('"""', 2)[2].lower()), word
    assert '"/yardviz/' not in code and "RemovalPolicy.RETAIN" not in code


def test_the_filled_accounts_open_their_plans_without_a_model(aws, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import ai
    import fill_test_site as site
    monkeypatch.setattr(ai, "ask_json", lambda *a, **k: pytest.fail("asked a model"))
    monkeypatch.setattr(map_spots, "look", lambda *a: pytest.fail("looked at a picture"))
    s3 = boto3.client("s3", region_name=REGION)
    links = site.fill(boto3.resource("dynamodb", region_name=REGION).Table("yardviz"), lambda key, path: s3.upload_file(str(path), BUCKET, key), "https://x", accounts=2)
    assert len(links) == 2 and all(link.startswith("https://x/api/auth/verify?id=") for link in links)
    query = dict(q.split("=") for q in links[0].split("?")[1].split("&"))
    r = call(api, "GET /api/auth/verify", query=query)
    cookies = [r["cookies"][0].split(";")[0]]
    assert "status=invalid" in call(api, "GET /api/auth/verify", query=query)["headers"]["Location"]      # once
    ids = [d["id"] for d in json.loads(call(api, "GET /api/me", cookies=cookies)["body"])["designs"]]
    plans = [json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": i}, query={"beds": "300"})["body"]) for i in ids]
    assert [bool(p["yard"]) for p in plans] == [False, True, True, False]
    assert [p["rebate"]["grass_sqft"] > 0 for p in plans] == [True, True, True, False]
    assert all(c["ok"] for c in plans[1]["rebate"]["checks"]) and not all(c["ok"] for c in plans[2]["rebate"]["checks"])


def test_the_worksheet_uses_the_citys_chart_and_says_what_an_even_spread_would_give():
    chart = {1: 1, 1.5: 2, 2: 3, 2.5: 5, 3: 7, 3.5: 10, 4: 13, 5: 20, 6: 28, 8: 50, 10: 79, 12: 113, 15: 177}
    design = {"prefs": {"sqft": 100, "lawn": "replace_all", "features": []}, "analysis": {"plants": []}}
    for width, value in chart.items():
        got = plan.rebate(design, {"plants": [{"name": "x", "quantity": 1, "mature_width_ft": width}]})
        assert got["worksheet"][0]["each_sqft"] == value, width
    shop = {"bed_sqft": 300, "plants": [{"name": "Deer grass", "quantity": 12, "mature_width_ft": 4, "container": "1 gallon"}]}
    first = plan.rebate(design, shop)["checks"][0]           # 156 sq ft of plants: 260% of 60 sq ft of grass, but 52% of all the beds
    assert not first["ok"] and "260%" in first["detail"] and "52%" in first["detail"]


def test_the_back_yard_sample_keeps_its_lawn_in_words_too():
    sys.path.insert(0, str(ROOT / "scripts"))
    import fill_test_site as site
    item, _ = site.design(site.DESIGNS[3], "u", 1)
    words = str({k: item["analysis"][k] for k in ("design_summary", "zones", "phasing")}).lower() + str(item["shopping"]["plants"]).lower()
    assert "remove the lawn" not in words and "driveway" not in words and "front door" not in words and "lawn stays" in words


def test_the_map_doesnt_say_full_grown_at_every_age():
    assert "drawn full grown" not in (WEB / "plantmap.js").read_text()


def test_a_removed_price_leaves_one_comma():
    assert plan.strip_amounts("Phase 2, about $4,000\u2013$12,000, when the budget allows: the patio.") == "Phase 2, when the budget allows: the patio."


def test_the_pack_leads_to_the_plant_editor_and_ends_with_the_inspection():
    pack, design = (WEB / "pack.js").read_text(), (WEB / "design.js").read_text()
    assert '"&plants"' in pack and "(&plants)?" in design and "Change the plants" in pack and "Change the plants" in (WEB / "design.html").read_text()
    for words in ("final inspection", "five years", "two weeks", "C-27", "Landscape Design Assistance"):
        assert words in pack, words


def test_one_cubic_yard_is_not_yards_and_a_back_yard_is_not_seen_from_the_street():
    for name in ("plan.js", "home-plan.js"):
        assert "unit(m" in (WEB / name).read_text(), name
    assert "!front && s.inside" in (WEB / "howto.js").read_text()
