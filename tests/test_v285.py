"""v28.5 (ADR-0049): fixes from the end-to-end site test."""
import json
import re
from pathlib import Path

import pytest

import emails
import options
import plants

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def page(name):
    return (WEB / name).read_text(encoding="utf-8")


LISTED = {"silver-blue agave": "Blue Glow agave", "'Little Ollie' dwarf olive": "Fruitless olive"}   # not on the list by these names


@pytest.mark.parametrize("style", list(options.STYLES))
def test_every_style_starts_from_plants_the_rebate_takes(style):
    """The City's rebate takes only very low and low water plants (WUCOLS Region 2). A lawn is the family style's own choice."""
    palette = options.STYLES[style]["palette"].split(";")[0]
    for name in palette.split(","):
        name = re.sub(r"^(low spreading|clipped) |\(.*?\)", "", name.strip()).strip()
        if name == "tall fescue lawn":
            continue
        found = plants.find(LISTED.get(name, name))
        assert found and plants.rebate_ok(found), (style, name, found and found["water"])
    assert "coneflower" not in str(options.STYLES).lower() and "roses" not in str(options.STYLES)


def test_the_examples_say_what_the_plant_list_says():
    words = {"VL": "very low", "LO": "low", "M": "moderate"}
    sample = json.loads(page("examples/sample-plan.json"))
    for p in sample["analysis"]["plants"]:
        assert p["water"] == words[plants.find(p["name"])["water"]], p["name"]
    native = json.loads(page("examples/demo.json"))["styles"]["california_native"]["budgets"]
    assert all(p["water"] in ("low", "very low") for b in native.values() for p in b["plants"])
    home = page("index.html")
    for name, water in re.findall(r"<li><span><strong>([^<]+)</strong>[^<]*</span><span class=\"water\">([\w ]+) water</span>", home):
        listed = plants.find(" ".join(reversed(name.replace("'", "").split(" ", 1))) if "Manzanita" in name else name)
        assert words[listed["water"]] == water, name


def test_nobody_is_promised_a_landscaper_before_one_has_joined():
    """When the first landscaper is in partners.json this fails: the home page and the help chat need the usual words back."""
    assert json.loads((ROOT / "services/app/partners.json").read_text()) == []
    assert "still signing up licensed local landscapers" in page("index.html") and page("index.html").count("<td>Waitlist</td>") == 2
    assert "No landscapers have joined yet" in (ROOT / "services/app/chat_knowledge.md").read_text()
    for name in ("design.html", "home-plan.html"):
        assert "still signing up licensed (CSLB C-27) landscapers" in page(name)
    for name in ("design.js", "home-plan.js"):
        assert "We'll introduce you to up to three" not in page(name)


@pytest.mark.parametrize("joined,said,not_said", [(False, "still signing up", "two business days"), (True, "two business days", "still signing up")])
def test_the_confirmation_email_is_honest_too(monkeypatch, joined, said, not_said):
    box = []
    monkeypatch.setattr(emails, "send_simple", lambda to, subject, text, html, **k: box.append((text, html)))
    monkeypatch.setattr(emails, "sender", lambda: "x")
    monkeypatch.setenv("SITE_URL", "https://example.com")
    emails.quote_confirmation("a@example.com", "Ana", "", True, joined=joined)
    assert all(said in part and not_said not in part for part in box[0])


def test_a_parkway_strip_is_not_offered_a_patio():
    assert 'strip: ["fire_pit", "patio_seating", "vegetable_beds", "seat_walls", "fountain"]' in page("design.js")
