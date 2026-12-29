"""v28.8 (ADR-0053): no path that nobody asked for, and the sign-in page stays when a sign-in has run out."""
from pathlib import Path

import pytest

import worker

JS = (Path(__file__).resolve().parents[1] / "web" / "design.js").read_text()
LABELS = {"style": "Pollinator", "area": "Front yard"}
SAID = "Decomposed granite or pea gravel pathways through focal drift"


def cleaned(prefs=None, **plan):
    plan = {"zones": [{"where": "center", "design": "Drifts of lavender and catmint in mulch."}], "materials": [SAID, "3 inch bark mulch"],
            "design_summary": "A garden.", **plan}
    return worker.clean_plan(plan, {"area": "front", "features": [], "labels": LABELS, **(prefs or {})})


def test_a_path_nobody_asked_for_leaves_the_plan():
    out = cleaned(picture="Lavender fills the beds. A winding gravel path crosses them. Mulch covers the ground.",
                  zones=[{"where": "center", "design": "Drifts of lavender in mulch. A pea gravel path runs through."},
                         {"where": "left", "design": "Decomposed granite path."}])
    assert out["materials"] == ["3 inch bark mulch"]
    assert out["picture"] == "Lavender fills the beds. Mulch covers the ground."
    assert [z["design"] for z in out["zones"]] == ["Drifts of lavender in mulch."]


@pytest.mark.parametrize("prefs", [{"features": ["path_walkway"]}, {"features": ["patio_seating"]}, {"notes": "a gravel path please"}, {"area": "back"}])
def test_a_path_that_was_asked_for_or_is_in_a_back_yard_stays(prefs):
    assert SAID in cleaned(prefs)["materials"]


@pytest.mark.parametrize("text", ["Gravel mulch beside the front path", "Bark mulch along the walk", "The existing gravel path stays",
                                  "Low grasses by the concrete walk", "Steel edging between mulch and walkway", "Stone edging at the path"])
def test_words_about_the_walk_that_is_there_stay(text):
    assert text in cleaned(materials=[text])["materials"]


def test_the_stone_walk_in_the_photo_stays_in_the_picture():
    said = "A flagstone walk leads to the porch. A winding gravel path crosses the beds."
    assert cleaned(picture=said, preserve=["Flagstone walk to the front door"])["picture"] == "A flagstone walk leads to the porch."


def test_the_sign_in_page_is_not_replaced():
    assert "signedOut.signedOut = true" in JS
    for name in ("function reopenPhoto(", "function loadDesign("):
        body = JS[JS.index(name):]
        assert "if (err.signedOut) { return; }" in body[body.index(".catch("):][:120]
