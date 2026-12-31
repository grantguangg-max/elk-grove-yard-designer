"""v24.3 (ADR-0028): one set of costs, kept plants aren't bought, an honest rebate line, a Pass total,
mobile copy, and counts that leave the founder's own testing out."""
import json
from pathlib import Path

import pytest
from conftest import call
from test_api import EMAIL, _finish, email_id, me_of, new_design, pass_on_sale, sign_in, sent  # noqa: F401
from test_worker import DESIGN_ID, design, item, run  # noqa: F401

import api
import funnel
import passes
import plan
import worker
from common import table

WEB = Path(__file__).resolve().parents[1] / "web"


def page(name):
    return (WEB / name).read_text()


def body(r):
    return json.loads(r["body"])


def counts():
    return funnel.totals(table().scan()["Items"], 1)


# ---------- P1: one set of costs ----------

@pytest.mark.parametrize("text,want", [
    ("Phase 1 ($6,000-$8,000): beds and the walk.", "Phase 1: beds and the walk."),
    ("Phase 1: front beds for about $6,500 to $9,000, then the path.", "Phase 1: front beds, then the path."),
    ("Start with the beds (~$4k), then the trees ($2,500–3,000).", "Start with the beds, then the trees."),
    ("Plant in fall; add the boulders in spring.", "Plant in fall; add the boulders in spring."),
])
def test_phasing_keeps_its_words_and_loses_its_prices(text, want):
    assert plan.strip_amounts(text) == want


def test_a_plant_the_design_keeps_is_marked_and_not_bought():
    zones = [{"where": "corner by the drive", "design": "Orange tree (existing young tree retained) with a ring of mulch"},
             {"where": "bed under the window", "design": "3 Deer grass and Salvia along the walk"}]
    plants = [{"name": "Orange tree"}, {"name": "Deer grass"}, {"name": "Salvia"}]
    assert plan.existing_names(plants, zones) == {"Orange tree"}
    d = {"analysis": {"plants": plants, "zones": zones, "phasing": "Phase 1 ($3,000): beds."}}
    shown = plan.public_analysis(d)
    assert [p.get("existing") for p in shown["plants"]] == [True, None, None]
    assert shown["phasing"] == "Phase 1: beds."
    assert plan._names(d) == ["Deer grass", "Salvia"]
    # A plant the homeowner chose is never taken for a kept one.
    chosen = {"analysis": {**d["analysis"], "plants": [{"name": "Orange tree", "chosen": True}]}}
    assert not plan.public_analysis(chosen)["plants"][0].get("existing")


def test_a_saved_list_drops_a_kept_plant():
    d = {"analysis": {"plants": [{"name": "Orange tree"}, {"name": "Deer grass"}],
                      "zones": [{"design": "keep the existing Orange tree"}]},
         "shopping": {"version": plan.LIST_VERSION, "plants": [{"name": "Orange tree", "quantity": 1},
                                                                {"name": "Deer grass", "quantity": 5}]}}
    assert [p["name"] for p in plan.shopping(d)["plants"]] == ["Deer grass"]


def test_the_plan_prompt_asks_for_new_plants_and_words_only_phasing():
    src = " ".join(Path(worker.__file__).read_text().replace("'\n        '", "").split())
    assert "never an existing plant the design keeps" in src
    assert "in words only: no dollar amounts" in src


def test_the_result_shows_kept_plants_without_a_price_or_lock():
    js = page("design.js")
    assert "Already in your yard" in js and "plant-kept" in js


# ---------- P2: an honest rebate line ----------

def _rebate_design(plants, shopping=None, features=()):
    d = {"prefs": {"sqft": 600, "lawn": "replace_all", "features": list(features)},
         "analysis": {"plants": plants, "zones": []}}
    if shopping is not None:
        d["shopping"] = {"version": plan.LIST_VERSION, "plants": shopping}
    return d


def test_rebate_status_says_only_what_it_checked():
    assert plan.rebate_status({"prefs": {"sqft": 600, "lawn": "keep"}, "analysis": {}}) is None
    low = [{"name": "Deer grass", "water": "low"}]
    assert plan.rebate_status(_rebate_design(low))["status"] == "unchecked"
    thirsty = plan.rebate_status(_rebate_design(low + [{"name": "Hydrangea", "water": "moderate"}]))
    assert thirsty["status"] == "changes" and thirsty["changes"] == ["Only very low or low water plants"]
    turf = plan.rebate_status(_rebate_design(low, features=["synthetic_turf"]))
    assert turf["changes"] == ["No artificial turf"]
    full = [{"name": "Deer grass", "quantity": 40, "mature_width_ft": 4}]
    met = plan.rebate_status(_rebate_design(low, shopping=full))
    assert met["status"] == "met" and met["changes"] == [] and met["estimate"] > 0
    # ADR-0057: a short list is sized to the beds. A plant that isn't sized, like one tree, still isn't enough.
    assert plan.rebate_status(_rebate_design(low, shopping=[{"name": "Deer grass", "quantity": 1, "mature_width_ft": 4}]))["status"] == "met"
    few = plan.rebate_status(_rebate_design([{"name": "Western redbud", "water": "low"}],
                                            shopping=[{"name": "Western redbud", "quantity": 1, "mature_width_ft": 12}]))
    assert few["status"] == "changes" and "At least 5 plants" in few["changes"]


def test_the_result_page_gets_the_rebate_status_and_the_tagged_plan(sent):  # noqa: F811
    cookies = sign_in(sent)
    design_id = body(new_design(cookies))["id"]
    _finish(design_id)
    table().update_item(Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET analysis = :a",
                        ExpressionAttributeValues={":a": {
                            "plants": [{"name": "Orange tree", "water": "moderate"}, {"name": "Deer grass", "water": "low"}],
                            "zones": [{"design": "Orange tree (existing, kept)"}], "phasing": "Phase 1 ($4,000): beds."}})
    shown = body(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id}))
    assert shown["analysis"]["plants"][0]["existing"] is True and shown["analysis"]["phasing"] == "Phase 1: beds."
    # The kept orange tree isn't a "plant to swap" for the rebate.
    assert shown["rebate_status"]["status"] == "unchecked"


def test_the_result_and_rebate_page_use_the_status():
    js = page("design.js")
    for text in ("rebate_status", "is-\" + ", "changes"):
        assert text in js
    rb = page("rebate.js")
    assert "County rebate paused" in rb and "Check your provider" in rb and "City rebate deadline passed" in rb
    assert 'id="rb-mobile-text"' in page("rebate.html")


# ---------- P3: the Pass has a total ----------

def test_a_new_pass_has_60_designs_and_each_design_uses_one(pass_on_sale):  # noqa: F811
    cookies = sign_in(pass_on_sale)
    passes.grant(user_pk=email_id(EMAIL))
    me = me_of(cookies)
    assert me["daily_limit"] == 10 and me["pass"]["designs_total"] == 60 and me["pass"]["designs_left"] == 60
    assert new_design(cookies)["statusCode"] == 200
    assert me_of(cookies)["pass"]["designs_left"] == 59


def test_a_used_up_pass_falls_back_to_the_free_designs(pass_on_sale):  # noqa: F811
    cookies = sign_in(pass_on_sale)
    passes.grant(user_pk=email_id(EMAIL))
    table().update_item(Key={"pk": email_id(EMAIL)}, UpdateExpression="SET pass_designs_left = :z",
                        ExpressionAttributeValues={":z": 2})
    assert me_of(cookies)["daily_limit"] == 3        # 2 left on the Pass, but the free 3 always
    for _ in range(3):
        assert new_design(cookies)["statusCode"] == 200
    assert me_of(cookies)["pass"]["designs_left"] == 0
    blocked = call(api, "POST /api/uploads", cookies=cookies)
    assert blocked["statusCode"] == 400 and "all 60 designs" in body(blocked)["error"]


def test_a_pass_bought_before_the_total_keeps_its_terms(pass_on_sale):  # noqa: F811
    cookies = sign_in(pass_on_sale)
    passes.grant(user_pk=email_id(EMAIL))
    table().update_item(Key={"pk": email_id(EMAIL)}, UpdateExpression="REMOVE pass_designs_left")
    assert me_of(cookies)["daily_limit"] == 10 and me_of(cookies)["pass"]["designs_left"] is None
    assert new_design(cookies)["statusCode"] == 200
    user = table().get_item(Key={"pk": email_id(EMAIL)})["Item"]
    assert "pass_designs_left" not in user
    passes.grant(user_pk=email_id(EMAIL))  # extended while running: still no total
    assert "pass_designs_left" not in table().get_item(Key={"pk": email_id(EMAIL)})["Item"]


def test_extending_a_pass_adds_another_60(pass_on_sale):  # noqa: F811
    sign_in(pass_on_sale)
    passes.grant(user_pk=email_id(EMAIL))
    passes.grant(user_pk=email_id(EMAIL))
    assert table().get_item(Key={"pk": email_id(EMAIL)})["Item"]["pass_designs_left"] == 120


def test_pass_copy_names_the_total():
    assert "60 designs" in page("terms.html") and "up to 10 a day" in page("terms.html")
    assert "60 over 30 days" in page("index.html")
    assert 'id="pass-total"' in page("design.html") and 'id="pass-total"' in page("pass.html")
    assert "unlimited" not in page("index.html").lower()


# ---------- P5 and small fixes: copy ----------

def test_mobile_homepage_copy():
    html = page("index.html")
    assert "Upload one photo and see your yard redesigned in a minute or two, with local plants and a ballpark cost." in html
    assert "hero-fine-wide" in html and "hero-fine-narrow" in html and "nav-more" in html
    assert "No landscapers have joined YardViz yet: we're still signing up licensed local landscapers, and there's an optional waitlist" in html
    css = page("styles.css")
    assert ".hero-fine-narrow" in css and ".nav-more" in css


def test_landscaper_headline_and_quote_wording():
    assert "See the yard, the design and the budget before your first call." in page("landscapers.html")
    assert "quote-shares" in page("design.html") and "Each landscaper gets:" in page("design.html")
    assert "cslb.ca.gov/OnlineServices/CheckLicenseII/LicenseDetail.aspx?LicNum=" in page("design.js")


# ---------- conversion counts without the founder's own testing ----------

INTERNAL = ["yv_internal=1"]


def test_new_counts_are_known_and_shown():
    names = [n for n, _ in funnel.EXTRAS]
    for name in ("home_cta_clicked", "photo_checked", "design_done", "design_retried", "design_failed", "quote_requested"):
        assert name in names
    assert "home_cta_clicked" in funnel.BROWSER_EVENTS
    assert "home_cta_clicked" in page("home.js")


def test_a_marked_device_is_not_counted(sent):  # noqa: F811
    assert call(api, "POST /api/event", {"name": "home_cta_clicked"}, cookies=INTERNAL)["statusCode"] == 200
    assert counts().get("home_cta_clicked", 0) == 0
    assert call(api, "POST /api/event", {"name": "home_cta_clicked"})["statusCode"] == 200
    assert counts()["home_cta_clicked"] == 1


def test_an_account_seen_on_a_marked_device_is_left_out_everywhere(sent):  # noqa: F811
    cookies = sign_in(sent)
    me_of(cookies + INTERNAL)                      # signed in on the marked phone
    assert email_id(EMAIL) in funnel.internal_pks()
    funnel._internal.update(pks=set(), at=0.0)     # another Lambda, a cold start
    call(api, "POST /api/event", {"name": "pro_choice_clicked"}, cookies=cookies)  # a different, unmarked laptop
    assert counts().get("pro_choice_clicked", 0) == 0
    design_id = body(new_design(cookies))["id"]
    assert table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]["internal"] is True


def test_other_people_are_still_counted(sent):  # noqa: F811
    cookies = sign_in(sent)
    design_id = body(new_design(cookies))["id"]
    assert "internal" not in table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    assert counts()["photo_checked"] == 1


def test_the_worker_counts_designs_unless_internal(design):  # noqa: F811
    run()
    assert counts()["design_done"] == 1
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET #s = :q, internal = :t",
                                ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":q": "queued", ":t": True})
    for k in [i["pk"] for i in table().scan()["Items"] if i["pk"].startswith(("EVENT#", "SEEN#"))]:
        table().delete_item(Key={"pk": k})
    run()
    assert item(design)["status"] == "done" and counts().get("design_done", 0) == 0
    # Each message starts counted again: the flag never leaks to the next person's design.
    worker.handler({"Records": [{"messageId": "m2", "body": json.dumps({"id": "b" * 32}), "attributes": {}}]}, None)
    assert funnel.request_internal is False


def test_a_test_purchase_is_not_a_sale(pass_on_sale):  # noqa: F811
    cookies = sign_in(pass_on_sale)
    me_of(cookies + INTERNAL)
    url = body(call(api, "POST /api/pass/checkout", cookies=cookies))["url"]
    order_id = url.split("client_reference_id=")[1].split("&")[0]
    passes.grant(order_id=order_id, payment_ref="pi_test_internal")
    assert counts().get("pass_paid", 0) == 0


def test_the_switch_is_on_the_design_page():
    js = page("design.js")
    assert "internal=(on|off)" in js and "yv_internal=" in js and "Secure; SameSite=Lax" in js
    assert "left out of the YardViz counts" in js


def test_kept_plants_stay_out_of_shares_matches_and_the_whole_home_list():
    import home_plan
    import homes
    import sharing
    kept = {"pk": "DESIGN#" + "c" * 32, "expires_at": 1798761600, "prefs": {"labels": {"style": "California native", "area": "Front yard"}},
            "analysis": {"plants": [{"name": "Orange tree", "water": "moderate"}, {"name": "Deer grass", "water": "low"}],
                         "zones": [{"design": "Orange tree (existing, retained)"}], "phasing": "First ($2,000) the beds."},
            "shopping": {"version": plan.LIST_VERSION, "plants": [{"name": "Orange tree", "quantity": 1}, {"name": "Deer grass", "quantity": 5}],
                         "materials": []}}
    assert "already in the yard" in sharing.render("s" * 12, kept)
    assert homes._pick_info(kept, lambda k: k)["plants"] == ["Deer grass"]
    assert [p["name"] for p in plan.saved_shopping(kept)["plants"]] == ["Deer grass"]
    assert "plan.saved_shopping(design)" in Path(home_plan.__file__).read_text()
    src = Path(worker.__file__).read_text()
    assert 'plan_extras.public_analysis(source)' in src and 'not p.get("existing")][:8]' in src
