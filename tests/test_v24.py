"""v24 (ADR-0026): homepage first screen, the two choices on the result, trust fixes, landscaper page."""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from conftest import call
from test_guests import body_of
from test_api import sent  # noqa: F401  (sent is a fixture)

import api
import estimate
import funnel
import options
from common import table

WEB = Path(__file__).resolve().parents[1] / "web"


def page(name):
    return (WEB / name).read_text()


def well_formed(html):
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    class Check(HTMLParser):
        stack = []

        def handle_starttag(self, tag, attrs):
            if tag not in void:
                self.stack.append(tag)

        def handle_endtag(self, tag):
            if tag in void:
                return
            assert self.stack and self.stack[-1] == tag, f"</{tag}> closes <{self.stack[-1] if self.stack else None}>"
            self.stack.pop()

    check = Check()
    check.stack = []
    check.feed(html)
    assert check.stack == []


@pytest.mark.parametrize("name", ["index.html", "design.html", "landscapers.html", "rebate.html", "plan.html", "demo.html"])
def test_pages_are_well_formed(name):
    well_formed(page(name))


# ---------- homepage ----------

def test_the_first_screen_has_both_ways_in():
    html = page("index.html")
    hero = html[html.index('<section class="hero">'):html.index('<section class="trust"')]
    assert "See your dream yard before you spend a dollar." in hero
    assert hero.index('id="hero-actions"') < hero.index('class="showcase"')       # buttons before the slider
    assert 'href="/design.html" data-cta>Design my yard free' in hero
    assert 'href="/demo.html" data-cta="sample">Try a sample yard' in hero
    assert "No email. No credit card. Your first design is free." in hero
    assert 'href="#start"' not in html and "hero-cta-sm" not in html            # no second tap
    assert " AI" not in hero                                                    # "YardViz designs", not AI


def test_nav_leads_with_designing_and_quiets_sign_in():
    nav = page("index.html").split('<nav class="nav"')[1].split("</nav>")[0]
    assert '<a class="pill" href="/design.html" data-cta>Design my yard free</a>' in nav
    assert '<a href="/design.html#signin">Sign in</a>' in nav
    assert 'href="/landscapers.html"' in nav


def test_the_home_page_hands_its_style_to_the_design_form():
    home = page("home.js")
    assert '"/demo.html" : "/design.html") + "?style=" + style' in home and "sticky-on" in home
    js = page("design.js")
    assert "/[?&]style=([a-z_]+)/" in js and "state.startStyle" in js
    assert 'id="sticky-cta"' in page("index.html")


def test_the_help_button_keeps_its_name_when_compact():
    assert '"aria-label": "Questions? Open the help chat"' in page("chat.js")
    assert "body.home .yvc-button span { display: none; }" in page("styles.css")


# ---------- result page ----------

def test_the_two_choices_sit_right_under_the_estimate():
    result = page("design.html").split('id="view-result"')[1]
    choices = result[result.index('id="next-step"'):result.index('id="quote-card"')]
    assert "I'll do it myself" in choices and "I want professional help" in choices
    assert 'id="rp-btn"' in choices and 'id="pro-btn"' in choices and 'href="/plan.html#sample"' in choices
    assert 'id="result-pass"' not in result and 'id="result-plan"' not in result
    assert '<div class="card quote-card" id="quote-card" hidden>' in result


def test_pro_choice_is_counted(sent):  # noqa: F811
    assert call(api, "POST /api/event", {"name": "pro_choice_clicked"})["statusCode"] == 200
    assert funnel.totals(table().scan()["Items"], 1)["pro_choice_clicked"] == 1


# ---------- budget ----------

@pytest.mark.parametrize("low,high,budget,status,gap_min,gap_max", [
    (5500, 15000, "5k_15k", "within", 0, 0),
    (10000, 23000, "5k_15k", "partial", 0, 8000),     # the sample plan: only $10,000-$15,000 fits
    (15000, 34000, "5k_15k", "edge", 0, 19000),       # the review's case: only the lowest estimate fits
    (16000, 30000, "5k_15k", "over", 1000, 15000),    # the minimum gap
    (15000, 34000, "not_sure", "", 0, 0),
    (40000, 90000, "over_30k", "", 0, 0),
])
def test_budget_fit(low, high, budget, status, gap_min, gap_max):
    fit = estimate.budget_fit(low, high, budget)
    assert fit["budget_status"] == status and fit["budget_gap_min"] == gap_min and fit["budget_gap_max"] == gap_max
    assert fit["over_budget"] is (status in ("partial", "edge", "over"))


def test_older_designs_get_the_budget_comparison_too():
    old = {"estimate": {"low": 15000, "high": 34000, "budget": "$5,000-$15,000", "over_budget": False},
           "prefs": {"budget": "5k_15k"}}
    assert api._with_budget_fit(old)["budget_status"] == "edge"
    new = {"estimate": {"low": 1, "high": 2, "budget_status": "within", "budget_gap_min": 0}, "prefs": {"budget": "5k_15k"}}
    assert api._with_budget_fit(new) is new["estimate"]


def test_the_result_says_over_budget_plainly():
    js = page("design.js")
    assert "Within or near your budget" not in js
    assert 'var yours = "your budget (" + String(e.budget || "").replace(/^Under /, "under ") + ")";' in js
    assert '"Only the lowest estimate fits " + yours' in js and "budget_gap_min" in js


# ---------- rebate ----------

def test_the_rebate_calculator_waits_for_a_city_customer():
    html = page("rebate.html")
    assert '<div id="rb-figures" hidden>' in html and 'id="rb-pick"' in html
    js = page("rebate.js")
    assert 'var show = pick === "city" && !CLOSED;' in js
    assert "Does the City of Sacramento send your water bill?" in page("design.js")


# ---------- plan tables and the sample ----------

def test_plan_tables_become_cards_on_phones():
    for name in ("plan.js", "home-plan.js"):
        assert "function cardify()" in page(name) and "cardify();" in page(name)
    assert "table.pl-cards thead { display: none; }" in page("styles.css")


def test_the_sample_yard_is_the_free_demo():
    html = page("design.html")
    assert '<a class="button secondary sample-btn" id="sample-btn" href="/demo.html">' in html
    js = page("design.js")
    assert 'window.location.replace("/demo.html")' in js and "startSample" not in js
    assert '"/demo.html" : "/design.html") + "?style=" + style' in page("home.js")


# ---------- landscapers ----------

def test_landscaper_page():
    html = page("landscapers.html")
    assert "C-27" in html and "never takes a commission" in html and "mailto:grant@yardviz.com" in html
    assert "founding-partner pilot is free through March 31, 2027" in html and "Pricing after the pilot hasn't been set" in html
    assert "flat fee" not in html
    assert "https://yardviz.com/landscapers.html" in page("sitemap.xml")


def test_a_failed_design_can_be_removed_from_its_page():
    assert 'id="problem-delete-btn"' in page("design.html")
    js = page("design.js")
    assert '$("#problem-delete-btn").addEventListener("click"' in js and "state.problemId = id;" in js


# ---------- v24.1: the launch plan's checks ----------

def test_sample_plan_starts_with_a_first_phase():
    import json
    plan = json.loads(page("examples/sample-plan.json"))
    fit = estimate.budget_fit(plan["estimate"]["low"], plan["estimate"]["high"], plan["prefs"]["budget"])
    assert {k: plan["estimate"][k] for k in fit} == fit
    assert plan["analysis"]["phasing"].startswith("Phase 1, about $6,500")
    assert 'id="pl-budget"' in page("plan.html") and "starts with a first phase" in page("plan.js")


def test_no_stale_rebate_offer_after_the_deadline():
    assert "Date.now() >= REBATE_DEADLINE" in page("design.js")
    assert "var DEADLINE = Date.UTC(2027, 2, 1, 8)" in page("rebate.js") and "CLOSED" in page("rebate.js")
    assert "Date.UTC(2027, 2, 1, 8)" in page("plan.js")


def test_the_quote_timeline_is_chosen_not_preset(sent):  # noqa: F811
    for name in ("design.html", "home-plan.html"):
        html = page(name)
        assert '<option value="" selected disabled>Choose one</option>' in html
        assert '<option value="1-3 months" selected>' not in html
    from test_api import QUOTE, _finish, new_design, sign_in
    cookies = sign_in(sent)
    did = body_of(new_design(cookies))["id"]
    _finish(did)
    r = call(api, "POST /api/designs/{id}/quote", {**QUOTE, "timeline": ""}, cookies=cookies, path={"id": did})
    assert r["statusCode"] == 400 and "when you'd like to start" in r["body"]


# ---------- v24.2: the demo ----------

def test_demo_content_matches_the_site():
    import json
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import make_demo
    import plants
    demo = json.loads(page("examples/demo.json"))
    examples = json.loads(page("examples/examples.json"))
    assert demo["before"] == examples["before"]
    assert {k: v["after"] for k, v in demo["styles"].items()} == {k: v for k, v in examples["after"].items()}
    fill = json.loads((Path(__file__).resolve().parents[1] / "samples" / "sample-yard.json").read_text())["prefill"]
    for key, style in demo["styles"].items():
        assert style == make_demo.style_entry(key, examples["after"][key], fill)   # rerun the script after changes
        assert all(plants.find(p["name"]) for p in style["plants"])


def test_each_sample_budget_has_its_own_picture():
    """The budget sits by the picture, which follows it: a smaller and a bigger version whose whole ballpark fits (ADR-0040, 0041)."""
    import json
    html, js = page("demo.html"), page("demo.js")
    assert html.index('id="demo-compare"') < html.index('name="demo-budget"') < html.index('id="demo-range"')
    offered = re.findall(r'name="demo-budget" value="(\w+)"', html)
    assert offered == [k for k in options.BUDGETS if k != "not_sure"] and all(k in js for k in offered)
    assert 'b === "under_5k" ? s.light : b === "15k_30k" || b === "over_30k" ? s.big : null' in js and "slider.setAfter(url)" in js
    assert "A new walk to the front door isn't included at this budget." in js
    assert "This yard doesn't need $30,000 or more" in js
    assert '"First phase: about " + areaText(v)' in js and "The tall shrubs and the ground behind them stay as they are." in js
    for key, style in json.loads(page("examples/demo.json"))["styles"].items():
        for version, budget in (("light", "under_5k"), ("big", "15k_30k")):
            v = style[version]
            assert estimate.budget_fit(v["estimate"]["low"], v["estimate"]["high"], budget)["budget_status"] == "within", key
            assert v["after"] != style["after"] and (WEB / v["after"]).exists() and v["plants"]
        assert style["light"]["estimate"]["high"] < style["estimate"]["high"] < style["big"]["estimate"]["high"]
        assert style["estimate"]["low"] <= options.BUDGETS["5k_15k"]["max"]


def test_the_budget_button_shows_only_when_there_is_a_lighter_version():
    assert 'var gap = budgetStatus(e, d.prefs) === "over";' in page("design.js")
    prefs = {"sqft": 550, "change": "balanced", "style": "california_native", "lawn": "no_lawn", "features": ["path_walkway"]}
    for budget, status, offered in (("under_5k", "over", True), ("5k_15k", "partial", False), ("15k_30k", "within", False)):
        p = {**prefs, "budget": budget}
        assert estimate.compute(p)["budget_status"] == status and bool(estimate.fit_budget(p)) is offered


def test_demo_makes_no_design_calls():
    js = page("demo.js")
    assert "/api/designs" not in js and "/api/sample" not in js and "/api/photos" not in js
    assert all(f'track("{name}")' in js for name in ("demo_started", "demo_result_viewed", "demo_to_design"))
    assert {"demo_started", "demo_result_viewed", "demo_to_design"} <= funnel.BROWSER_EVENTS
    assert "https://yardviz.com/demo.html" in page("sitemap.xml")
