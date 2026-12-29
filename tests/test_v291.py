"""v29.1 (ADR-0056): what held up from the second test of the whole site."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import area
import options
import photo_check
import plan
import plant_facts
import plants
import worker

WEB = Path(__file__).resolve().parents[1] / "web"


@pytest.mark.parametrize("name,why,wrong", [
    ("Santa Barbara daisy", "California native with yellow blooms from spring to fall", ["color", "native"]),
    ("Santa Barbara daisy (Erigeron karvinskianus)", "Small white and pink daisies nearly all year", []),
    ("Santa Barbara daisy", "Low mounds that feed native bees", []), ("Russian sage", "Evergreen, with purple blooms in summer", ["evergreen"]),
    ("Grosso lavender", "Purple flowers in winter", ["season"]), ("May Night salvia", "Low-water perennial with violet spikes", ["water"]),
    ("Cleveland sage", "California native with blue flowers", []), ("Blue Glow agave", "Blue rosettes with red edges", []),
    ("Blanket flower", "Red and gold flowers all summer", []), ("Gaura", "Not a California native, but easy", [])])
def test_a_reason_is_held_against_the_list(name, why, wrong):
    assert plant_facts.problems(why, plant_facts.listed(name)) == wrong


def test_a_name_that_means_several_plants_has_no_facts():
    assert plant_facts.listed("Lavender") is None and plant_facts.listed("Some rare fern") is None


def test_our_own_sentences_and_pages_agree_with_the_list():
    for p in plants.catalog():
        assert not plant_facts.problems(plant_facts.sentence(p), p), p["name"]
    assert plant_facts.NATIVE | plant_facts.UNSURE <= {p["name"] for p in plants.catalog()} and not plant_facts.NATIVE & plant_facts.UNSURE

    def reasons(x):
        if isinstance(x, dict):
            if x.get("name") and x.get("why"):
                yield x
            for v in x.values():
                yield from reasons(v)
        elif isinstance(x, list):
            for v in x:
                yield from reasons(v)
    for page in ("demo", "sample-plan"):
        found = list(reasons(json.loads((WEB / f"examples/{page}.json").read_text())))
        assert found and plant_facts.corrected(found)[1] == 0


def test_older_designs_are_corrected_when_they_are_shown():
    design = {"analysis": {"plants": [{"name": "Santa Barbara daisy", "why": "Yellow blooms, a California native"}, {"name": "Mystery plant", "why": "Yellow blooms"}],
                           "zones": [{"where": "front", "design": "A drift of yellow Santa Barbara daisy by the walk."}]}}
    a = plan.public_analysis(design)
    assert a["plants"][0]["why"] == "White-pink daisies from March to November" and a["plants"][1]["why"] == "Yellow blooms"
    assert a["zones"][0]["design"] == "A drift of Santa Barbara daisy by the walk."
    assert "yellow" in design["analysis"]["zones"][0]["design"]                 # the saved one is left as it is


def test_the_planner_gets_the_flowers_of_the_style():
    assert "Santa Barbara daisy: white-pink daisies, not a California native" in worker.design_rules("pollinator_cottage")
    for style in options.STYLES:
        assert "Checked facts" in worker.design_rules(style)


def box(i, label, left, right):
    return {"id": i, "kind": "plant", "label": label, "points": [[left, 100], [right, 100], [right, 700]]}


YARD = [box("p1", "Mature shade tree", 0, 300), box("p2", "Small olive tree", 700, 900), box("p3", "Shrubs by the porch", 400, 600)]
CASES = [("Large mature tree on left", ["p1"], "gone"), ("Large mature tree on left", ["p2"], ""), ("Large mature tree", ["p1"], "unsure"),
         ("Large mature tree", ["p1", "p2"], "gone"), ("Oak tree on the right", ["p2"], "gone"), ("Bushes near the tree", ["p1", "p2"], ""),
         ("Bushes near the tree", ["p3"], "gone"), ("Brick border", ["p1", "p2", "p3"], ""), ("Large mature tree on left", [], "")]


@pytest.mark.parametrize("name,replaced,state", CASES)
def test_a_replaced_plant_is_not_kept(name, replaced, state):
    assert area.kept_names([name], YARD, set(replaced)) == ([] if state == "gone" else [name])


def test_the_form_and_the_server_agree():
    node = shutil.which("node")
    if not node:
        pytest.skip("needs node")
    run = "global.window = {};\n" + (WEB / "keep.js").read_text() + """
var plants = %s, cases = %s;
console.log(JSON.stringify(cases.map(function (c) { return window.YVKeep.state(c[0], plants, function (p) { return c[1].indexOf(p.id) >= 0; }); })));
""" % (json.dumps(YARD), json.dumps(CASES))
    out = subprocess.run([node, "-e", run], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [c[2] for c in CASES]


def test_the_drawing_is_not_told_to_keep_a_tree_and_to_remove_it():
    prefs, plan_ = {"keep": [], "found_trees": []}, {"preserve": []}
    assert any("every existing tree" in x for x in worker.kept_things(prefs, plan_, {"replace": ["Rose bush"]}))
    kept = worker.kept_things(prefs, plan_, {"replace": ["Mature shade tree"]})
    assert not any("every existing tree" in x for x in kept) and any("not on the list of plants to remove" in x for x in kept)


def test_notes_on_the_photo_end_between_words():
    answer = {"is_yard": True, "yard_fraction": 0.6, "sqft_basis": "the garage door (about 16 ft wide, typical) " * 8, "tip": "Step back a little further " * 20}
    out = photo_check.decide(answer)
    assert out["tip"].endswith("\u2026") and out["prefill"]["sqft_basis"].endswith("\u2026") and len(out["prefill"]["sqft_basis"]) <= 161


def test_the_rebate_worksheet_adds_up():
    for r in (json.loads((WEB / "examples/sample-plan.json").read_text())["rebate"],
              plan.rebate({"prefs": {"sqft": 400, "lawn": "replace_all"}, "analysis": {"plants": []}},
                          {"plants": [{"name": "Deer grass", "quantity": 6, "mature_width_ft": 4}, {"name": "Cleveland sage", "quantity": 7, "mature_width_ft": 5}]})):
        assert all(w["total_sqft"] == int(round(w["each_sqft"] * w["quantity"])) for w in r["worksheet"])
        assert r["coverage_sqft"] == sum(w["total_sqft"] for w in r["worksheet"] if w["eligible"])
