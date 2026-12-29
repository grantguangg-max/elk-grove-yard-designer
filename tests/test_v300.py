"""v30.0 (ADR-0064): one set of numbers on the project plan."""
import pytest

import plan
import plants
import quantities
from test_v297 import WEB

PREFS = {"sqft": 420, "lawn": "replace_all", "change": "makeover", "features": ["fountain", "seat_walls"]}


def row(name, botanical, width, quantity=5):
    return {"name": name, "botanical_name": botanical, "quantity": quantity, "container": "1 gallon", "mature_width_ft": width}


def material(item, unit="cubic yards", prefs=PREFS, others=()):
    return quantities.materials([{"item": item, "quantity": 9, "unit": unit}, *others], prefs, (), 400)[0]


def test_gravel_is_worked_out_from_the_ground_it_covers():
    got = material("River rock or pea gravel, 1 inch deep, for a 6-foot-diameter fountain base")
    assert got["quantity"] == 0.1 and got["unit"] == "cubic yards" and "28 sq ft, 1 in deep" in got["note"]      # the list said 1.5
    assert material("Pea gravel around the fountain, 1 inch deep", "tons")["quantity"] == 0.1
    assert material("Dark gravel, 3 inches deep")["quantity"] == pytest.approx(400 * 1.1 * 3 / 324, abs=0.5)
    path = material("Decomposed granite for the path, 3 inches", prefs={**PREFS, "features": ["path_walkway"]}, others=[{"item": "Bark mulch", "quantity": 1, "unit": "cubic yards"}])
    assert path["quantity"] == 1.5 and "the walk" in path["note"]


def test_what_cannot_be_worked_out_says_so():
    assert "measure" in material("Steel edging", "linear feet")["note"] and material("Steel edging", "linear feet")["quantity"] == 9
    mulch = [{"item": "Bark mulch", "quantity": 1, "unit": "cubic yards"}]
    assert "measure" in material("Dark gravel, 2 inches", others=mulch)["note"]            # which part of the beds?
    assert "measure" in material("Dark gravel", others=[{"item": "Tan pebbles", "quantity": 1, "unit": "tons"}])["note"]
    assert "note" not in material("Drip irrigation kit with smart controller", "kit")


@pytest.mark.parametrize("name,botanical,said,width", [
    ("Little Ollie dwarf olive", "Olea europaea 'Little Ollie'", 1.5, 6), ("Westringia 'Wynyabbie Gem'", "Westringia fruticosa 'Wynyabbie Gem'", 2, 6),
    ("Lomandra 'Katrinus Deluxe'", "Lomandra 'Katrinus Deluxe'", 1.5, 3.5), ("Westringia 'New One'", "Westringia fruticosa 'New One'", 1, 3), ("Odd plant", "Oddia", 1.5, 1.5)])
def test_plants_stand_at_their_full_width(name, botanical, said, width):
    got = quantities.sized({"plants": [row(name, botanical, said)]}, PREFS)["plants"][0]
    assert got["mature_width_ft"] == got["spacing_ft"] == width


def test_the_plans_words_count_no_plant_called_by_half_its_name():
    names = ["Lomandra 'Katrinus Deluxe'", "Westringia 'Wynyabbie Gem'", "'Blonde Ambition' blue grama grass"]
    zones = [{"where": "by the fountain", "design": "Six Lomandra in two-gallon pots around a 6 ft fountain, 8 clipped Westringia along the wall, 20 'Blonde Ambition' grasses and 3 boulders."}]
    a = plan.public_analysis({"analysis": {"plants": [{"name": n} for n in names], "zones": zones}})
    assert a["zones"][0]["design"] == "Lomandra around a 6 ft fountain, clipped Westringia along the wall, 'Blonde Ambition' grasses and 3 boulders."


def test_a_tip_about_extra_plants_follows_the_list():
    rows = [{"name": "Blue grama", "quantity": 55, "spacing_ft": 2}, {"name": "Toyon", "quantity": 80, "spacing_ft": 8}]
    got = quantities.tips(["Buy 10% extra Blonde Ambition grass, about 3 plants", "Plant in fall.", "Get two spare emitters and 3 extra plants"], rows)
    assert len(got) == 2 and "6 more Blue grama" in got[0] and got[1] == "Plant in fall."


def test_the_same_water_rating_everywhere():
    assert plants.rating("Little Ollie dwarf olive") == "LO"
    design = {"prefs": {**PREFS, "style": "modern_low_maintenance"},
              "analysis": {"plants": [{"name": "Little Ollie dwarf olive", "water": "very low", "water_checked": False}, {"name": "Oddia", "water": "low", "water_checked": False}]}}
    shown = {p["name"]: p["water"] for p in plan.public_analysis(design)["plants"]}
    sheet = {w["name"]: w for w in plan.rebate(design, {"plants": [row("Little Ollie dwarf olive", "", 6), row("Oddia", "", 2)]})["worksheet"]}
    assert shown["Little Ollie dwarf olive"] == sheet["Little Ollie dwarf olive"]["water"] == "low" and sheet["Little Ollie dwarf olive"]["eligible"]
    assert sheet["Oddia"]["unchecked"] and not sheet["Oddia"]["eligible"]


def test_features_take_their_ground_off_measured_beds():
    got = quantities.sized({"plants": [row("Deer grass", "", 4)]}, PREFS, beds=624)
    assert got["bed_sqft"] == 624 - quantities.FEATURE_SQFT["fountain"] - quantities.FEATURE_SQFT["seat_walls"]
    assert got["photo_bed_sqft"] == quantities.bed_sqft(PREFS)
    assert quantities.sized({"plants": []}, {**PREFS, "features": ["path_walkway"]}, beds=624)["bed_sqft"] == 624      # the walk was measured


def test_the_page_says_where_the_cost_comes_from():
    js = (WEB / "plan.js").read_text()
    assert "still comes from the photo, not from your measurements" in js and "mt.note" in js
    assert "noValidate" in (WEB / "plantmap.js").read_text()


def test_two_mulches_never_both_cover_all_the_beds():
    """A cottage yard listed bark for the beds and granite for the parkway strip, and got 6.5 cubic yards of each."""
    rows = [{"item": "Decomposed granite mulch, 3 inches deep for parkway strip", "quantity": 2, "unit": "cubic yards"}, {"item": "Bark mulch, 3 inches deep", "quantity": 5, "unit": "cubic yards"}]
    strip, bark = quantities.materials(rows, {"features": []}, [], 673)
    assert bark["quantity"] == 6.5 and strip["quantity"] == 1.0
    assert strip["note"] == "for about 100 sq ft, 3 in deep: measure your own and order to match"
    alone = quantities.materials(rows[:1], {"features": []}, [], 673)[0]
    assert alone["quantity"] == 6.5
