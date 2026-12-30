"""The rebate check counts plants as the shopping list does, and the printed plan has no nearly empty pages."""
import json

import plan
from test_v297 import WEB


def test_a_seed_packet_is_not_counted_as_a_plant():
    sample = json.loads((WEB / "examples/sample-plan.json").read_text())
    plants = sample["shopping"]["plants"]
    listed = sum(p["quantity"] for p in plants if p["container"] != "seed")
    detail = next(c["detail"] for c in sample["rebate"]["checks"] if c["label"] == "At least 5 plants")
    assert detail == f"{listed} eligible plants on the list."
    row = lambda name, container, n: {"name": name, "container": container, "quantity": n, "mature_width_ft": 3}
    design = {"prefs": {"sqft": 700, "lawn": "replace_all", "features": []}, "analysis": {"plants": []}}
    got = plan.rebate(design, {"plants": [row("Deer grass", "1 gallon", 4), row("California poppy", "seed", 2)]})
    check = next(c for c in got["checks"] if c["label"] == "At least 5 plants")
    assert not check["ok"] and check["detail"].startswith("4 ")           # packets don't make up the City's five plants
    assert [w.get("seed", False) for w in got["worksheet"]] == [False, True] and got["worksheet"][1]["quantity"] == 2
    assert got["coverage_sqft"] == 28 == got["worksheet"][0]["total_sqft"]      # nor for its coverage (ADR-0073)


def test_the_first_printed_page_uses_both_columns():
    css = (WEB / "styles.css").read_text()
    assert "#pl-doc > .pl-page:not(.hp-area) > .pl-two { display: block; columns: 2;" in css
