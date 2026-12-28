"""v27.1: the written plan matches the picture and the shopping list. From Grant's first live design."""
import pytest

import plan
import worker
from test_picture_rules import prefs

LIVE = [
    {"where": "Right front lawn area", "design": "7 Coyote brush (3-4 ft); 9 Pacific Mist manzanita (18-24 in) in front; 6 Deer grass; 5 Cleveland sage."},
    {"where": "Bed in front of the kept shrubs under the front window", "design": "Low plantings only to keep existing shrubs visible: 6 Pacific Mist "
     "manzanita (18-24 in) and 5 California fuchsia (12-18 in) in drifts, with mulch."},
    {"where": "Path from driveway to front door", "design": "4 ft wide decomposed granite path with steel edging, running from the driveway landing to "
     "the porch steps in a gentle curve. Flanked by low plantings (manzanita) on both sides."}]
NAMES = ["Pacific Mist manzanita", "Cleveland sage", "Deer grass", "California fuchsia", "Toyon", "Coyote brush"]
SUMMARY = "A native yard. A decomposed granite path will guide visitors from the driveway to the front door, flanked by layered plants."


@pytest.mark.parametrize("text,name,kept", [
    ("Low plantings only to keep existing shrubs visible: 6 Deer grass (18 in)", "Deer grass", False),
    ("5 Deer grass in front of the existing roses", "Deer grass", False),
    ("Deer grass kept low along the walk", "Deer grass", False),
    ("5 Deer grass, keeping the walk clear", "Deer grass", False),
    ("Keep existing shrubs, add Deer grass", "Deer grass", False),
    ("Keep the existing lawn edge with Toyon behind", "Toyon", False),
    ("retain the mature Orange tree and underplant with 5 Deer grass", "Orange tree", True),
    ("Orange tree (existing young tree retained) with a ring of mulch", "Orange tree", True),
    ("The Orange tree stays, with mulch", "Orange tree", True),
    ("Keep 2 Orange trees", "Orange tree", True),
    ("Existing roses and Orange tree stay", "Orange tree", True),
])
def test_only_words_about_the_plant_itself_mark_it_as_kept(text, name, kept):
    assert plan.existing_names([{"name": name}], [{"where": "bed", "design": text}]) == ({name} if kept else set())


def live(**extra):
    plants = [{"name": n, **({"existing": True} if n.startswith("Pacific") else {})} for n in NAMES]
    return {"pk": "DESIGN#1", "analysis": {"plants": plants, "zones": LIVE}, **extra}


def test_a_wrong_mark_saved_with_a_design_goes_away_and_the_plant_is_bought():
    assert not any(p.get("existing") for p in plan.public_analysis(live())["plants"])
    assert plan._names(live()) == NAMES


def test_a_list_that_missed_a_plant_is_made_once_more_and_only_once(monkeypatch):
    short = {"version": plan.LIST_VERSION, "plants": [{"name": n, "quantity": 3} for n in NAMES[1:]]}
    d = live(shopping=short)
    assert not plan.has_list(d) and plan.saved_shopping(d) is None
    # The model leaves the plant out again: the list counts as made all the same.
    monkeypatch.setattr(plan.ai, "ask_json", lambda *a, **k: {"plants": [{"name": n, "quantity": 3, "mature_width_ft": 2} for n in NAMES[1:]]})
    d["shopping"] = plan.make_list(d)
    assert plan.has_list(d) and plan.shopping(d)["plants"]
    # A list of a design with no wrong mark is never made again.
    clean = {"pk": "DESIGN#2", "analysis": {"plants": [{"name": n} for n in NAMES], "zones": LIVE}, "shopping": short}
    assert plan.has_list(clean)


def test_the_plan_names_no_start_the_picture_does_not_show():
    seen = "tan decomposed granite with dark edging, from sidewalk through lawn to front porch steps"
    zones, summary = plan.as_drawn(LIVE, SUMMARY, seen)
    assert zones[2]["where"] == "Path to the front door"
    assert zones[2]["design"].startswith("4 ft wide decomposed granite path with steel edging, running to the porch steps in a gentle curve.")
    assert zones[2]["design"].endswith("The picture shows where it starts.")
    assert summary == "A native yard. A decomposed granite path will guide visitors to the front door, flanked by layered plants."
    assert zones[:2] == LIVE[:2]


@pytest.mark.parametrize("seen", [
    "", None, "tan decomposed granite", "tan granite, from the driveway to the front door",       # nothing clear, or the same way
    "tan path from the sidewalk to the door; gray path from the gate to the patio"])                # two paths
def test_the_plans_own_route_stays_when_the_picture_does_not_clearly_differ(seen):
    assert plan.as_drawn(LIVE, SUMMARY, seen) == (LIVE, SUMMARY)


def test_a_listed_plant_without_a_place_goes_before_the_drawing():
    p = {"plants": [{"name": n} for n in NAMES], "zones": LIVE, "design_summary": SUMMARY,
         "phasing": "Install the path first, then plant the larger shrubs (toyon, coyote brush) and mid-layer plants. Prune toyon in year two."}
    out = worker.placed(dict(p), prefs())
    assert "Toyon" not in [x["name"] for x in out["plants"]] and len(out["plants"]) == 5
    assert out["phasing"] == "Install the path first, then plant the larger shrubs (coyote brush) and mid-layer plants."
    mine = {**prefs(), "plants": [{"name": "Toyon", "look": "toyon"}]}               # the homeowner's own choice stays
    assert len(worker.placed(dict(p), mine)["plants"]) == 6
    bare = {**p, "zones": [{"where": "front", "design": "Low natives in drifts with mulch."}]}
    assert len(worker.placed(bare, prefs())["plants"]) == 6


def test_short_names_and_cultivars_count_as_placed():
    zones = [{"where": "bed", "design": "6 Lomandra 'Breeze', 4 Red yucca, 7 Carex 'Evergold' drifts of manzanita and California poppies."}]
    names = ["Lomandra 'Breeze' or similar compact cultivar", "Red yucca (Hesperaloe parviflora)", "Carex oshimensis 'Evergold'",
             "Pacific Mist manzanita", "California poppy", "Festuca 'Blonde Ambition'"]
    assert plan.unplaced([{"name": n} for n in names], zones) == ["Festuca 'Blonde Ambition'"]


@pytest.mark.parametrize("text,want", [
    ("Plant sage, toyon, and poppies.", "Plant sage, and poppies."), ("Plant sage and toyon.", "Plant sage."),
    ("Plant toyon and sage.", "Plant sage."), ("Plant sage first. Add the toyon later.", "Plant sage first.")])
def test_taking_a_plant_out_of_a_sentence(text, want):
    assert plan.without_names(text, ["Toyon"]) == want


def test_long_areas_are_cut_between_words():
    assert plan.shorten("Mulch between all plants", 20) == "Mulch between all…"
    assert plan.shorten("Mulch", 20) == "Mulch"
