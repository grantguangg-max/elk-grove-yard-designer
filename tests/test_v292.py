"""v29.2 (ADR-0057): how many plants comes from the size of the beds, and every page says the same number."""
import copy
import json
import math
from pathlib import Path

import estimate
import options
import plan
import quantities

WEB = Path(__file__).resolve().parents[1] / "web"
PREFS = {"sqft": 1000, "lawn": "replace_all", "change": "makeover", "features": []}


def shop(*rows, materials=()):
    return {"version": plan.LIST_VERSION, "tips": [], "materials": list(materials),
            "plants": [{"name": n, "quantity": q, "container": c, "mature_width_ft": w} for n, q, c, w in rows]}


def cover(plants):
    return sum(p["quantity"] * math.pi * (p["mature_width_ft"] / 2) ** 2 for p in plants if p.get("spacing_ft"))


def test_the_plants_fill_the_beds_whatever_the_model_said():
    for sqft in (300, 1000, 3000):
        for said in (2, 9, 60):
            out = quantities.sized(shop(("Cleveland sage", said, "1 gallon", 3), ("Deer grass", said, "1 gallon", 3)), {**PREFS, "sqft": sqft})
            assert out["bed_sqft"] == sqft
            assert abs(cover(out["plants"]) / sqft - 0.7) < 0.06
    # Our own list sets the width and so the spacing, not the model.
    assert [p["spacing_ft"] for p in out["plants"]] == [5, 4]


def test_a_plant_the_plan_has_more_of_stays_ahead():
    out = quantities.sized(shop(("Deer grass", 4, "1 gallon", 4), ("California fuchsia", 12, "1 gallon", 3)), PREFS)["plants"]
    assert out[1]["quantity"] / out[0]["quantity"] > 2.5


def test_trees_seed_and_accents_dont_grow_with_the_yard():
    big = {**PREFS, "sqft": 3000}
    out = {p["name"]: p for p in quantities.sized(shop(("Western redbud", 1, "15 gallon", 10), ("California poppy", 2, "seed", 1),
                                                       ("Blue Glow agave", 3, "1 gallon", 2), ("Deer grass", 7, "1 gallon", 4)), big)["plants"]}
    assert out["Western redbud"]["quantity"] == 1 and "spacing_ft" not in out["Western redbud"]
    assert out["California poppy"]["quantity"] == 2
    assert out["Blue Glow agave"]["quantity"] <= 30 < out["Deer grass"]["quantity"]


def test_beds_leave_out_the_lawn_that_stays_and_the_features():
    assert quantities.bed_sqft(PREFS) == 1000
    assert quantities.bed_sqft({**PREFS, "lawn": "replace_part"}) == 700
    assert quantities.bed_sqft({**PREFS, "change": "refresh"}) == 600
    patio = {**PREFS, "features": ["patio_seating"]}
    assert quantities.bed_sqft(patio) == 850
    assert quantities.bed_sqft(patio, features_out=["patio_seating"]) == 1000      # it never got into the picture
    assert quantities.bed_sqft({**patio, "sqft": 200}) == 100                      # never more than half


def test_mulch_covers_the_same_beds():
    mulch = [{"item": "Shredded bark mulch, 3 inches deep", "quantity": 99, "unit": "cubic yards"}, {"item": "Flagstone", "quantity": 1, "unit": "ton"}]
    out = quantities.sized(shop(("Deer grass", 7, "1 gallon", 4), materials=mulch), {**PREFS, "sqft": 648})["materials"]
    assert out[0]["quantity"] == 6.0 and out[1]["quantity"] == 1 and "measure" in out[1]["note"]


def design():
    return {"pk": "DESIGN#1", "prefs": PREFS,
            "analysis": {"design_summary": "Seven deer grass by the walk.",
                         "plants": [{"name": "Deer grass", "water": "low"}, {"name": "Western redbud", "water": "low"}],
                         "zones": [{"where": "bed", "design": "One western redbud, 8 ft tall, with 7 deer grass (1-gallon, 18 in. tall) at 24 in. o.c. and 3 boulders."}]},
            "shopping": shop(("Deer grass", 7, "1 gallon", 4), ("Western redbud", 1, "15 gallon", 12))}


def test_the_saved_list_is_not_changed_and_asking_twice_gives_the_same():
    d = design()
    before = copy.deepcopy(d["shopping"])
    first = plan.shopping(d)
    assert plan.shopping(d) == first == plan.saved_shopping(d) and d["shopping"] == before


def test_the_list_and_the_worksheet_have_the_same_numbers():
    d = design()
    s = plan.shopping(d)
    rows = plan.rebate(d, s)["worksheet"]
    assert [(p["name"], p["quantity"]) for p in s["plants"]] == [(w["name"], w["quantity"]) for w in rows]


def test_the_plans_words_name_no_other_number():
    a = plan.public_analysis(design())
    assert a["zones"][0]["design"] == "One western redbud, 8 ft tall, with deer grass (1-gallon, 18 in. tall) and 3 boulders."
    assert a["design_summary"] == "Deer grass by the walk."
    names = [plan._word("Lavender 'Provence'"), plan._word("Cleveland sage")]
    assert quantities.without_counts("Mulch 3 in. deep with 5 to 7 Cleveland sage and Lavender 'Provence' (7, 2 ft).", names) == \
        "Mulch 3 in. deep with Cleveland sage and Lavender 'Provence' (2 ft)."
    kept = "A 4 ft wide path, 12 feet long, spaced around 3 large boulders."
    assert quantities.without_counts(kept, names) == kept


def test_the_sample_plan_follows_the_same_rule():
    s = json.loads((WEB / "examples/sample-plan.json").read_text())
    again = quantities.sized(s["shopping"], s["prefs"])
    assert [p["quantity"] for p in again["plants"]] == [p["quantity"] for p in s["shopping"]["plants"]]
    assert again["bed_sqft"] == s["shopping"]["bed_sqft"]


def test_the_plan_page_shows_spacing_and_says_to_measure():
    js = (WEB / "plan.js").read_text()
    assert "spacing_ft" in js and "Measure your beds" in js and 'id="pl-beds"' in (WEB / "plan.html").read_text()


MIXES = {  # what the planner used in saved designs of each style
    "california_native": [("Pacific Mist manzanita", 7), ("Cleveland sage", 5), ("Deer grass", 6), ("California fuchsia", 5), ("Blue-eyed grass", 8)],
    "modern_low_maintenance": [("Autumn sage", 5), ("Coast rosemary", 5), ("Red yucca", 6), ("Breeze dwarf mat rush", 9), ("Blue Glow agave", 7)],
    "pollinator_cottage": [("Russian sage", 5), ("Gaura", 5), ("Blanket flower", 6), ("Purple coneflower", 6), ("Grosso lavender", 7), ("Walker's Low catmint", 16)],
    "family_lawn_lite": [("Breeze dwarf mat rush", 7), ("Coast rosemary", 5), ("Grosso lavender", 7), ("Blanket flower", 5)],
}


def test_the_ballpark_cost_leaves_room_for_the_plants():
    """The page says so. Installed prices, half 1 gallon and half 5 gallon: $37.50 to $67.50 a plant, $60 to $120 a cubic yard of mulch (ADR-0057)."""
    assert set(MIXES) == set(options.STYLES)
    for style, mix in MIXES.items():
        for change in options.CHANGE:
            for lawn in ("replace_part", "replace_all"):
                for sqft in (300, 1000, 2880):
                    prefs = {"style": style, "change": change, "lawn": lawn, "sqft": sqft, "features": [], "budget": "15k_30k"}
                    mulch = [{"item": "Bark mulch, 3 inches", "quantity": 1, "unit": "cubic yards"}]
                    out = quantities.sized(shop(*[(n, q, "1 gallon", 2) for n, q in mix], materials=mulch), prefs)
                    count, yards = sum(p["quantity"] for p in out["plants"]), out["materials"][0]["quantity"]
                    line = estimate.parts(prefs)[0]
                    assert count * 37.5 + yards * 60 < 0.6 * line["low"] and count * 67.5 + yards * 120 < 0.6 * line["high"], prefs
