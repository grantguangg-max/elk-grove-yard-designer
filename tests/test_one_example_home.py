"""Every page shows the homepage's example home, and never calls it a real one."""
import json
import re

from test_v297 import WEB

SAMPLE = json.loads((WEB / "examples/sample-plan.json").read_text())


def test_every_page_shows_the_homepage_home():
    for path in WEB.glob("*.html"):
        for name in re.findall(r"/examples/([\w-]+\.jpg)", path.read_text()):
            assert name.startswith("home-"), (path.name, name)
    for name in ("rebate.html", "landscapers.html"):
        html = (WEB / name).read_text()
        assert SAMPLE["before_url"] in html and html.count(SAMPLE["after_url"]) == 2, name       # on the page and in a shared link
    rebate = (WEB / "rebate.html").read_text()
    assert "A real Sacramento-area front yard" not in rebate and "An example front yard, before and after" in rebate


def test_the_sample_request_matches_the_sample_plan():
    html = (WEB / "landscapers.html").read_text()
    facts = dict(re.findall(r"<dt>(\w+)</dt><dd>([^<]+)</dd>", html))
    assert facts["Area"] == f"Front yard, about {SAMPLE['prefs']['sqft']} sq ft"
    assert facts["Budget"].replace("\u2013", "-") == SAMPLE["prefs"]["labels"]["budget"]
    assert facts["Lawn"] == "Replace all of it" and SAMPLE["prefs"]["lawn"] == "replace_all"
    names = {p["name"].lower() for p in SAMPLE["analysis"]["plants"]}
    assert all(p.lower() in names for p in facts["Plants"].split(", "))
