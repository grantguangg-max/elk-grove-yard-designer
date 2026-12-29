"""v29.4 (ADR-0059): one plant's row of the shopping list is free, and stays the same in the paid list."""
from pathlib import Path

import pytest

import plan
import quantities

WEB = Path(__file__).resolve().parents[1] / "web"
NAMES = ["Western redbud", "Blue Glow agave", "Cleveland sage", "Deer grass", "California fuchsia"]


def design(sqft=400, names=NAMES, **more):
    return {"pk": "DESIGN#1", "prefs": {"sqft": sqft, "lawn": "replace_all", "features": [], "change": "makeover", "area": "front"},
            "analysis": {"plants": [{"name": n} for n in names], "zones": []}, "estimate": {}, **more}


def paid(d, counts=(1, 3, 7, 5, 9)):
    return {"version": plan.LIST_VERSION, "asked": plan._names(d), "materials": [], "tips": [], "preview": plan.preview(d),
            "plants": [{"name": n, "quantity": c, "container": "5 gallon", "mature_width_ft": 4} for n, c in zip(NAMES, counts)]}


def test_the_example_is_a_plant_with_a_known_size():
    row = plan.preview(design())
    assert row["name"] == "Cleveland sage" and row["container"] == "1 gallon" and row["quantity"] > 1
    assert plan.preview(design(800))["quantity"] > row["quantity"]
    assert plan.preview(design(names=["Western redbud", "Blue Glow agave", "Some rare fern"])) is None and plan.preview(design(sqft=0)) is None


@pytest.mark.parametrize("sqft", [120, 400, 2880])
def test_the_paid_list_keeps_the_number_that_was_shown(sqft):
    d = design(sqft)
    shown = plan.preview(d)
    bought = {**d, "shopping": paid(d)}
    row = next(p for p in plan.shopping(bought)["plants"] if p["name"] == shown["name"])
    assert {k: row[k] for k in ("quantity", "container", "spacing_ft")} == {k: shown[k] for k in ("quantity", "container", "spacing_ft")}
    assert plan.preview(bought) == shown
    fill = [p for p in plan.shopping(bought)["plants"] if p.get("spacing_ft")]
    assert 0.55 <= quantities._cover(fill) / shown["bed_sqft"] <= 0.85


def test_a_list_from_before_gives_its_own_row():
    d = design()
    old = paid(d)
    old.pop("preview")
    d["shopping"] = old
    row = plan.preview(d)
    assert row and row["quantity"] == next(p for p in plan.shopping(d)["plants"] if p["name"] == row["name"])["quantity"]


def test_making_the_list_saves_what_was_shown(monkeypatch):
    d = design()
    monkeypatch.setattr(plan.ai, "ask_json", lambda *a, **k: {"plants": [{"name": n, "quantity": 5, "container": "1 gallon", "mature_width_ft": 3} for n in NAMES]})
    assert plan.make_list(d)["preview"] == plan.preview(d)


def test_both_buttons_say_the_same():
    page = (WEB / "design.html").read_text()
    assert page.count(">Save my design and continue free</button>") == 2
