"""The sample plan shows the homepage's example home, and its numbers come from the site's own code."""
import json
import sys

from test_v297 import WEB, needs_node, node

sys.path.insert(0, str(WEB.parent / "scripts"))
import make_sample_plan  # noqa: E402

SAMPLE = json.loads((WEB / "examples/sample-plan.json").read_text())


def test_the_sample_plan_is_what_the_code_says_today():
    assert SAMPLE == json.loads(json.dumps(make_sample_plan.build())), "run scripts/make_sample_plan.py"


def test_the_sample_plan_shows_the_homepage_design():
    home = json.loads((WEB / "examples/examples.json").read_text())
    demo = json.loads((WEB / "examples/demo.json").read_text())
    design = demo["styles"]["california_native"]["budgets"]["15k_30k"]
    assert SAMPLE["before_url"] == "/" + home["before"] and SAMPLE["after_url"] == "/" + home["after"]["california_native"] == "/" + design["after"]
    assert {k: SAMPLE["estimate"][k] for k in ("low", "high")} == design["estimate"] and SAMPLE["prefs"]["sqft"] == demo["sqft"]
    assert {p["name"] for p in SAMPLE["analysis"]["plants"]} == {p["name"] for p in design["plants"]}
    assert all(c["ok"] for c in SAMPLE["rebate"]["checks"])


@needs_node
def test_the_sample_map_matches_the_picture():
    out = node(f"var p = {json.dumps(SAMPLE)}, y = M.yard(p.yard), s = M.fromPicture(y, p.shopping.plants, p.seen); y.spots = y.spots.concat(s.built);"
               "console.log(JSON.stringify({ y: y, s: s, out: M.place(y, p.shopping.plants, s), bad: M.problem(p.yard) }));")
    walk = next(v for v in out["y"]["paving"] if v["name"] == "Walk")
    left, right = walk["x"], walk["x"] + walk["w"]
    names = [p["name"] for p in SAMPLE["shopping"]["plants"]]
    at = lambda name: [q for q in out["out"]["placed"] if names[q["key"]] == name]
    assert out["bad"] == "" and not any(out["out"]["short"].values()) and out["s"]["found"] == len(names)
    assert all(q["x"] < left for q in at("Deer grass") + at("John Dourley manzanita")) and len(at("Deer grass")) == 4
    assert all(q["x"] > right for q in at("Western redbud") + at("Cleveland sage") + at("Blue-eyed grass"))
    assert [b["kind"] for b in out["s"]["built"]] == ["patio"] and out["s"]["built"][0]["x"] < left


def test_mulch_for_the_beds_does_not_choose_the_path():
    js = (WEB / "howto.js").read_text()
    assert '.replace(/(?:decomposed )?(?:granite|gravel) mulch/gi, "mulch")' in js
