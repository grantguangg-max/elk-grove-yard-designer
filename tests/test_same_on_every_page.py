"""Footers, menus, the example price and the Pass say the same on every page (ADR-0067)."""
import json
import re

import pytest
from test_v297 import WEB

DEMO = json.loads((WEB / "examples/demo.json").read_text())
SAMPLE = json.loads((WEB / "examples/sample-plan.json").read_text())
PAGES = ["index", "demo", "rebate", "landscapers", "design", "pass", "terms", "privacy", "verified", "unsubscribed", "404", "photo-credits"]


def page(name):
    return (WEB / f"{name}.html").read_text()


@pytest.mark.parametrize("name", PAGES)
def test_the_footer_reaches_every_part_of_the_site(name):
    html = page(name)
    footer = html[html.index("<footer>"):html.index("</footer>")]
    for link in ("/", "/demo.html", "/rebate.html", "/landscapers.html", "/design.html#signin", "/terms.html", "/privacy.html", "mailto:grant@yardviz.com"):
        assert f'href="{link}"' in footer, (name, link)


@pytest.mark.parametrize("name", ["index", "demo", "terms", "privacy", "404", "photo-credits"])
def test_the_menu_is_the_homepages(name):
    html = page(name)
    nav = html[html.index('<nav class="nav"'):html.index("</nav>")]
    assert re.findall(r">([^<>]+)</a>", nav) == ["Lawn rebate", "How it works", "What you get", "For landscapers", "Sign in", "Design my yard free"]


def test_the_homepage_example_is_the_sample_plan():
    home = page("index")
    box = home[home.index('class="sample-head"'):home.index("Example only.")]
    est = SAMPLE["estimate"]
    assert f"${est['low']:,} – ${est['high']:,}" in box and f"{SAMPLE['prefs']['sqft']} sq ft" in box
    names = {p["name"] for p in SAMPLE["analysis"]["plants"]}
    assert set(re.findall(r"<li><span><strong>([^<]+)</strong>", box)) <= names


def test_the_homepage_says_low_water_only_when_the_plants_are():
    home = (WEB / "home.js").read_text()
    for style in ("california_native", "modern_low_maintenance", "pollinator_cottage"):
        waters = {p["water"] for p in DEMO["styles"][style]["budgets"]["15k_30k"]["plants"]}
        said = re.search(style + r': \["([^"]+)"', home).group(1)
        assert said == ("Low water" if waters <= {"low", "very low"} else "Mostly low water"), style


def test_every_list_of_the_pass_names_the_map_and_the_whole_home_plan():
    for name in ("index", "design", "pass", "terms"):
        text = page(name).lower()
        assert "planting map" in text and "whole-home plan" in text, name


def test_one_button_name_and_one_time():
    for path in WEB.glob("*.html"):
        text = path.read_text()
        assert "Unlock my project plan" not in text and "5 minutes" not in text and "— YardViz</title>" not in text, path.name
