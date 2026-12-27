"""The Pass as rebate help until the City's deadline, and the City's cost rules (ADR-0033)."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
DEADLINE = "Date.UTC(2027, 2, 1, 8)"


def page(name):
    return (WEB / name).read_text()


def test_the_rebate_wording_is_off_unless_the_script_turns_it_on():
    home = page("index.html")
    assert '<div class="price-rebate" data-rebate-season="on" hidden>' in home and '<ul data-rebate-season="off">' in home
    design = page("design.html")
    assert '<div class="ns-rebate" id="rp-rebate" hidden>' in design and '<h3 id="rp-general-title">' in design


def test_every_rebate_offer_ends_on_the_same_date():
    for name in ("app.js", "design.js", "rebate.js"):
        assert DEADLINE in page(name), name
    assert "Date.now() < REBATE_DEADLINE" in page("design.js")
    for part in ("rb-pass", "rb-pass-sample", "rb-pass-fine"):
        assert f'id="{part}"' in page("rebate.html") and f'"{part}"' in page("rebate.js")


def test_each_offer_says_who_qualifies_and_who_decides():
    home, design, rebate = page("index.html"), page("design.html"), page("rebate.html")
    for text in (home[home.index("price-rebate"):home.index('data-rebate-season="off"')],
                 design[design.index('id="rp-rebate"'):design.index('id="rp-general-title"')],
                 rebate[rebate.index('id="rb-pass"'):rebate.index("data-answer=\"county\"")]):
        assert "City of Sacramento water customers" in text and "The City decides" in text.replace("the City decides", "The City decides")


def test_the_site_does_not_promise_the_application_or_approval():
    everything = " ".join(page(n) for n in ("index.html", "design.html", "rebate.html", "plan.js", "home-plan.js")).lower()
    for phrase in ("it's the plan your application needs", "this plan can help", "guaranteed", "possible cost after the rebate"):
        assert phrase not in everything


def test_the_calculator_counts_only_what_the_city_pays_back():
    js, html = page("rebate.js"), page("rebate.html")
    assert "var LABOR_CAP = 800;" in js and "Math.min(dollars(labor), LABOR_CAP)" in js
    assert 'id="rb-materials"' in html and 'id="rb-labor"' in html and 'id="rb-cost"' not in html
    for item in ("boulders", "border materials", "soil amendments", "seeds", "tools"):
        assert len(re.findall(item, html, re.I)) >= 2, item
