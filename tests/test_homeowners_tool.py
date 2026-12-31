"""Homeowner's tool first, and one question after a design (ADR-0077)."""
import json
import re

import pytest
from conftest import call
from test_admin import call_admin
from test_api import sent, sign_in  # noqa: F401  (sent is a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401
from test_v297 import WEB

import api
import funnel
import plan
from common import table
from test_same_on_every_page import PAGES


def answer(cookies, design_id, **body):
    return call(api, "POST /api/designs/{id}/answer", body, cookies=cookies, path={"id": design_id})


def row(design_id):
    return table().get_item(Key={"pk": f"DESIGN#{design_id}"}).get("Item")


def test_one_tap_is_an_answer_and_the_words_can_follow(sent, model, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(funnel, "count", lambda name, who=None: seen.append(name))
    cookies, design_id = _design(sent)
    page = lambda: json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert page()["answer"] is None
    assert answer(cookies, design_id, use="maybe")["statusCode"] == 200
    assert page()["answer"] == {"use": "maybe", "missing": ""}
    assert answer(cookies, design_id, use="no", missing="  More\n shade " + "x" * 400)["statusCode"] == 200
    said = page()["answer"]
    assert said["use"] == "no" and said["missing"].startswith("More shade x") and len(said["missing"]) == 300
    assert [n for n in seen if n.startswith("answer_")] == ["answer_maybe"]          # one design, one count
    status, got = call_admin("GET /api/admin/summary")
    assert status == 200 and [(a["use"], a["missing"][:10]) for a in got["answers"]] == [("no", "More shade")]
    assert "owner@example.com" not in json.dumps(got["answers"])


@pytest.mark.parametrize("body", [{}, {"use": "perhaps"}, {"use": ["yes"]}, {"use": "yes", "missing": {"a": 1}}])
def test_a_wrong_answer_is_refused(sent, model, body):  # noqa: F811
    cookies, design_id = _design(sent)
    assert answer(cookies, design_id, **body)["statusCode"] == 400 and "answer" not in row(design_id)


def test_only_the_owner_of_a_finished_design_can_answer(sent, model):  # noqa: F811
    cookies, design_id = _design(sent)
    other = sign_in(sent, "other@example.com")
    assert answer(other, design_id, use="yes")["statusCode"] == 400
    assert answer(None, design_id, use="yes")["statusCode"] in (400, 401)
    table().update_item(Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "processing"})
    assert answer(cookies, design_id, use="yes")["statusCode"] == 400 and "answer" not in row(design_id)


def test_the_answer_goes_with_the_design_and_grants_own_stay_out(sent, model, monkeypatch):  # noqa: F811
    cookies, design_id = _design(sent)
    monkeypatch.setattr(funnel, "internal_pks", lambda: {email_id("owner@example.com")})
    seen = []
    monkeypatch.setattr(funnel, "count", lambda name, who=None: seen.append(name))
    assert answer(cookies, design_id, use="yes", missing="private words")["statusCode"] == 200
    assert "answer_yes" not in seen and call_admin("GET /api/admin/summary")[1]["answers"] == []
    import sharing
    assert "private words" not in sharing.render("s", row(design_id)) + json.dumps(plan.public_analysis(row(design_id)), default=str)
    assert call(api, "DELETE /api/designs/{id}", cookies=cookies, path={"id": design_id})["statusCode"] == 200
    assert row(design_id) is None


def test_the_question_is_on_the_design_page_and_in_the_privacy_page():
    html = (WEB / "design.html").read_text()
    card = html[html.index('id="ask-card"'):html.index('id="plan-card"')]
    assert "Would you use this plan?" in card and "What's missing?" in card and 'maxlength="300"' in card
    assert re.findall(r'data-use="(\w+)"', card) == list(api.ANSWERS)
    assert html.index('id="next-step"') < html.index('id="ask-card"') < html.index('id="plan-card"')
    assert "Your answer about a design, if you give one" in (WEB / "privacy.html").read_text()
    assert {"answer_yes", "answer_maybe", "answer_no"} <= {n for n, _ in funnel.EXTRAS}


def test_the_homepage_leads_with_the_homeowners_tool():
    html = (WEB / "index.html").read_text()
    assert "Homeowner's yard planner" in html and "ready-to-quote" not in html and "Quotes only" not in html
    steps = html[html.index('id="how"'):html.index('id="plan"')]
    assert "Plant it your way" in steps and "optional waitlist" in steps
    rows = re.findall(r'<th scope="row">([^<]+)</th>', html)
    assert rows[-1] == "Help finding a licensed landscaper (optional)"


@pytest.mark.parametrize("name", [p for p in PAGES if p != "landscapers"])
def test_every_footer_says_planning_tool_first(name):
    html = (WEB / f"{name}.html").read_text()
    footer = html[html.index("<footer"):]
    assert "YardViz is a referral service" not in footer
    if name != "demo" and "not a contractor" in footer:
        assert "a yard planning tool and an optional referral service, not a contractor" in footer


def test_the_consent_to_share_keeps_its_words():
    for name in ("design", "home-plan"):
        assert "so they can contact me about a quote. YardViz is a referral service, not a contractor." in (WEB / f"{name}.html").read_text()


def test_the_test_copy_shows_its_version():
    """Runs the bar's own code, without CDK: only a deploy would notice a mistake in it."""
    code = (WEB.parent / "infra/stacks/preview_stack.py").read_text()
    space = {"__file__": str(WEB.parent / "infra/stacks/preview_stack.py")}
    exec("import subprocess\nfrom pathlib import Path\n" + code[code.index("def version()"):code.index("BEACON =")], space)
    assert f"version {space['version']()}." in space["BANNER"] and "@media print { [data-test-copy] { display: none } }" in space["BANNER"]


def test_every_page_rounds_the_rebate_down():
    """141 sq ft is $352.50: the design page said $353 and the plan $352 (ChatGPT's test, December 30)."""
    assert int(141 * plan.REBATE_RATE) == 352
    assert "Math.floor(d.grass_sqft * 2.5)" in (WEB / "design.js").read_text() and "Math.floor(n)" in (WEB / "rebate.js").read_text()


def test_a_cost_that_is_partly_over_is_near_the_budget_on_every_page():
    for name in ("design", "plan", "demo"):
        js = (WEB / f"{name}.js").read_text()
        assert "of this range fits" not in js and '"Near " + ' in js and "The high end is about" in js


def test_the_cost_picture_names_the_lines_it_leaves_out():
    parts = [p["label"].lower() for p in json.loads((WEB / "examples/sample-plan.json").read_text())["estimate_parts"]]
    assert len(parts) == 6 and "tree" in " ".join(parts[4:]) and "patio" in " ".join(parts[4:])       # the picture shows the first four
    assert "Two more lines in this example, a shade tree and a patio" in (WEB / "index.html").read_text()
