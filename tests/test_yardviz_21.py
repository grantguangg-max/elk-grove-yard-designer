"""YardViz 2.1: one cost everywhere after measuring, and counts of the new tools (ADR-0076)."""
import json
import re

import passes
import pytest
from conftest import call
from test_api import sent, sign_in  # noqa: F401  (sent is a fixture)
from test_plan_funnel import _design, email_id, model  # noqa: F401
from test_v297 import WEB, needs_node, node
from test_yardviz_2 import YARD, keep

import api
import emails
import estimate
import funnel
import home_plan
import map_spots
import plan
import sharing
from common import table

QUOTE = emails.quote_request          # the `sent` fixture replaces it


def yards():
    """Many shapes of yard: every driveway side, with and without a walk, a lawn, a strip and things that stay."""
    out = [YARD]
    for side in ("left", "right", "none"):
        for left in (0, 1.5, 12, 15.5, 30):
            for lawn in (0, 6, 80):
                for strip in (0, 4.5):
                    for spots in ([], [{"x": 4, "y": 4, "w": 5, "kind": "shrub"}, {"x": 9, "y": 9, "w": 21, "kind": "tree"}]):
                        out.append({"width": 40.5, "depth": 18, "drive": {"side": side, "width": 0 if side == "none" else 16.5},
                                    "walk": {"on": left > 0, "left": left, "width": 4 if left else 0}, "lawn": {"width": lawn}, "strip": {"depth": strip}, "spots": spots, "at": 1})
    return out


@needs_node
def test_the_server_measures_the_beds_like_the_map_does():
    ys = yards()
    js = node("console.log(JSON.stringify(%s.map(function (m) { return M.yard(m).sqft; })));" % json.dumps(ys))
    assert [plan.yard_beds(api._to_dynamo(y)) for y in ys] == [n if 20 <= n <= 20000 else None for n in js]


@pytest.mark.parametrize("broken", [None, {}, {"width": 40}, {**YARD, "drive": None}, {**YARD, "lawn": {}}])
def test_measurements_that_make_no_sense_change_nothing(broken):
    assert plan.yard_beds(broken) is None
    design = {"prefs": {"area": "front", "sqft": 420, "style": "california_native"}, "estimate": {"low": 5000, "high": 9000}, "yard": broken}
    assert plan.costed(design) == (design["prefs"], design["estimate"])


@pytest.fixture
def measured(sent, model, monkeypatch):  # noqa: F811
    """A front yard with a Pass, measured with a tape: (cookies, id, its plan)."""
    monkeypatch.setattr(map_spots, "look", lambda design, *a: design)
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    row = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    table().update_item(Key={"pk": row["pk"]}, UpdateExpression="SET estimate = :e", ExpressionAttributeValues={":e": api._to_dynamo(estimate.compute(row["prefs"]))})
    assert keep(cookies, design_id, YARD)["statusCode"] == 200
    beds = plan.yard_beds(YARD)
    got = json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query={"beds": str(beds)})["body"])
    assert got["estimate"]["measured"] is True
    return cookies, design_id, got


def item(design_id):
    return table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]


def test_the_design_page_and_the_list_show_the_plans_numbers(measured):
    cookies, design_id, full = measured
    page = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert page["estimate"] == full["estimate"] and page["estimate_parts"] == full["estimate_parts"]
    assert page["grass_sqft"] == full["rebate"]["grass_sqft"] == page["rebate_status"]["grass_sqft"]
    assert page["rebate_status"]["estimate"] == full["rebate"]["estimate"]
    assert (page["estimate"]["photo_low"], page["estimate"]["photo_high"]) != (page["estimate"]["low"], page["estimate"]["high"])
    row = next(d for d in json.loads(call(api, "GET /api/me", cookies=cookies)["body"])["designs"] if d["id"] == design_id)
    assert row["cost"] == [full["estimate"]["low"], full["estimate"]["high"]] and row["measured"] is True and row["mapped"] is True


def test_without_measurements_the_photos_numbers_stay(sent, model):
    cookies, design_id = _design(sent)
    row = item(design_id)
    page = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id})["body"])
    assert page["grass_sqft"] == estimate.grass_sqft(row["prefs"]) and not (page["estimate"] or {}).get("measured")
    listed = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])["designs"][0]
    assert listed["measured"] is False


def test_the_whole_home_plan_counts_the_measured_yard(measured):
    _, design_id, full = measured
    design = item(design_id)
    home = {"pk": "HOME#h", "areas": {"front": {"label": "Front yard", "kind": "front", "pick": design_id}}}
    got = home_plan.build(home, {design_id: design}, lambda k: k)
    view = got["areas"][0]["views"][0]
    assert (view["low"], view["high"], view["grass_sqft"]) == (full["estimate"]["low"], full["estimate"]["high"], full["rebate"]["grass_sqft"])
    assert view["measured_sqft"] == full["estimate"]["planted_sqft"] and view["photo_low"] == full["estimate"]["photo_low"]
    assert [p["quantity"] for p in got["shopping"]] == [p["quantity"] for p in full["shopping"]["plants"]]


def test_quote_emails_and_the_shared_page_say_measured(measured, monkeypatch):
    _, design_id, full = measured
    design, mail = item(design_id), []
    money = f"${full['estimate']['low']:,}-${full['estimate']['high']:,}"
    monkeypatch.setattr(emails, "send_with_attachments", lambda to, subject, text, *a, **k: mail.append(text))
    priced = {**design, "estimate": plan.costed(design)[1]}
    ask = {"name": "A", "email": "a@example.com", "zip": "95814"}
    QUOTE("l@example.com", "", ask, priced, b"", b"", "a@example.com")
    emails.home_quote_request("l@example.com", "", ask, [{"name": "Front yard", "design": priced}], 1, [], "a@example.com")
    assert all(money in m and "sq ft of beds measured by the homeowner" in m for m in mail) and len(mail) == 2
    html = sharing.render("s1", design)
    assert "sq ft of measured beds" in html and f"${full['estimate']['low']:,}" in html


def test_the_maps_own_count_is_kept_until_the_yard_is_measured_again(measured):
    cookies, design_id, _ = measured
    query = {"beds": str(plan.yard_beds(YARD)), "fit": "0-2"}
    full = json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query=query)["body"])
    assert [p["quantity"] for p in full["shopping"]["plants"]] == [2]
    assert item(design_id)["yard"]["fit"] == "0-2" and [p["quantity"] for p in plan.saved_shopping(item(design_id))["plants"]] == [2]
    call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": design_id}, query={"beds": "300", "fit": "0-1"})
    assert item(design_id)["yard"]["fit"] == "0-2"                       # other measurements than the saved ones
    keep(cookies, design_id, {**YARD, "at": 2000})
    assert "fit" not in item(design_id)["yard"]


def test_the_new_tools_are_counted(sent, model, monkeypatch):
    seen = []
    monkeypatch.setattr(funnel, "count", lambda name, who=None: seen.append(name))
    cookies, design_id = _design(sent)
    passes.grant(user_pk=email_id("owner@example.com"), pass_days=30)
    keep(cookies, design_id, YARD)
    keep(cookies, design_id, {**YARD, "at": 2000})                       # changing them isn't a second yard
    for name in ("rebate_pack_opened", "guide_opened"):
        assert call(api, "POST /api/event", {"name": name}, cookies=cookies)["statusCode"] == 200
    assert [n for n in seen if n in ("yard_measured", "rebate_pack_opened", "guide_opened")] == ["yard_measured", "rebate_pack_opened", "guide_opened"]
    assert {"yard_measured", "rebate_pack_opened", "guide_opened"} <= {n for n, _ in funnel.EXTRAS}
    assert '!sample && !packed' in (WEB / "plan.js").read_text() and 'if (!sample) { try { fetch("/api/event"' in (WEB / "plant.js").read_text()


def test_the_rebate_page_says_what_the_pass_drafts():
    html = (WEB / "rebate.html").read_text()
    assert "so you draw it yourself" not in html and "draw the City's plan sketch and send" not in html
    assert html.count("front yard you measure") == 3 and "The City decides who is approved" in html


def test_the_homepage_screens_exist_and_link_the_sample_plan():
    html = (WEB / "index.html").read_text()
    pics = re.findall(r'src="/(screens/[^"]+)"', html)
    assert pics == ["screens/see-it.jpg", "screens/price-it.jpg", "screens/plant-it.jpg"]
    assert all((WEB / p).stat().st_size < 150_000 for p in pics) and 'href="/plan.html#sample">See the complete sample plan' in html
    low, high = (json.loads((WEB / "examples/sample-plan.json").read_text())["estimate"][k] for k in ("low", "high"))
    assert f"ballpark cost, ${low:,} to ${high:,}" in html               # the picture shows these: run scripts/home_screens.js when they change


def test_the_design_page_keeps_the_photos_estimate_for_reference():
    js = (WEB / "design.js").read_text()
    assert "Updated using your measurements" in js and "From the photo alone it was" in js
    assert "your design page still shows that" not in (WEB / "plan.js").read_text()


def test_the_privacy_page_says_what_of_the_measurements_is_shared():
    html = (WEB / "privacy.html").read_text()
    assert "those distances aren't shared" in html and "total square feet of planting beds" in html


@pytest.mark.parametrize("name", ["design", "plan", "home-plan", "plant", "admin", "demo", "chat"])
def test_no_function_is_named_twice(name):
    """A second function with the same name silently replaces the first: in 2.0 that switched off "Replace some plants" (openPlants)."""
    names = re.findall(r"^  function (\w+)\(", (WEB / f"{name}.js").read_text(), re.M)
    assert len(names) == len(set(names)), sorted({n for n in names if names.count(n) > 1})
