"""v20 (ADR-0020): My home: areas, picks, matching a connected area, side yards."""
import io
import json

import pytest
from conftest import BUCKET, GOOD_CHECK, call
from PIL import Image
from test_api import EMAIL, _finish, new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_guests import body_of, done, guest_call, guest_design
from test_worker import DESIGN_ID, design, item, run  # noqa: F401  (fixtures)

import api
import estimate
import funnel
import homes
import options
import photo_check
import worker
from common import email_id, table


def body(r):
    return json.loads(r["body"])


def home_of(cookies):
    return body(call(api, "GET /api/home", cookies=cookies))["home"]


def area(home, aid):
    return next((a for a in home["areas"] if a["id"] == aid), None)


# ---------- the module ----------

def test_area_ids_labels_and_connections():
    assert homes.area_id({"area": "front"}) == "front"
    assert homes.area_id({"area": "other", "area_label": "Pool area!"}) == "other-pool-area"
    assert homes.label_for({"area": "left"}) == "Left side yard"
    assert homes.label_for({"area": "other", "area_label": "Pool area"}) == "Pool area"
    assert homes.connects_to("left") == ["front", "back"] and homes.connects_to("other-pool") == []


# ---------- designs join the home ----------

def test_first_design_makes_the_home_and_the_area(sent):  # noqa: F811
    cookies = sign_in(sent)
    assert home_of(cookies) is None
    design_id = body(new_design(cookies))["id"]
    home = home_of(cookies)
    front = area(home, "front")
    assert home["name"] == "My home" and front["label"] == "Front yard" and front["versions"] == 1
    assert front["pick"] is None and front["connects_to"] == ["left", "right", "strip"]
    saved = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    assert saved["area_id"] == "front" and saved["home_id"] == home["id"]
    # A second design, a variant: same home, same area, counted.
    _finish(design_id)
    variant = body(call(api, "POST /api/designs/{id}/variant", cookies=cookies, path={"id": design_id}))["id"]
    assert table().get_item(Key={"pk": f"DESIGN#{variant}"})["Item"]["area_id"] == "front"
    assert area(home_of(cookies), "front")["versions"] == 2
    shown = body(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": design_id}))
    assert shown["area_id"] == "front" and shown["match"] is None


def test_pick_star_and_later(sent):  # noqa: F811
    cookies = sign_in(sent)
    first = body(new_design(cookies))["id"]
    _finish(first)
    home_id = home_of(cookies)["id"]
    assert homes.auto_pick(home_id, "front", first) is True
    second = body(call(api, "POST /api/designs/{id}/variant", cookies=cookies, path={"id": first}))["id"]
    _finish(second)
    assert homes.auto_pick(home_id, "front", second) is False  # the first stays the pick
    home = home_of(cookies)
    assert area(home, "front")["pick"]["id"] == first and area(home, "front")["pick"]["after_url"]
    assert call(api, "POST /api/home/later", cookies=cookies)["statusCode"] == 200
    assert home_of(cookies)["next_later"] is True
    r = call(api, "POST /api/home/pick", {"designId": second}, cookies=cookies)
    assert r["statusCode"] == 200
    home = home_of(cookies)
    assert area(home, "front")["pick"]["id"] == second and home["next_later"] is False


def test_only_your_finished_designs_can_be_picked(sent):  # noqa: F811
    cookies = sign_in(sent)
    queued = body(new_design(cookies))["id"]
    assert call(api, "POST /api/home/pick", {"designId": queued}, cookies=cookies)["statusCode"] == 400
    other = sign_in(sent, "someone@example.com")
    theirs = body(new_design(other))["id"]
    _finish(theirs)
    assert call(api, "POST /api/home/pick", {"designId": theirs}, cookies=cookies)["statusCode"] == 400
    assert call(api, "POST /api/home/pick", {"designId": "x"}, cookies=cookies)["statusCode"] == 400


# ---------- side yards and named areas ----------

def test_side_yard_uses_and_keep_items(sent):  # noqa: F811
    cookies = sign_in(sent)
    r = new_design(cookies, area="left", sideUse="dog", keep=["AC unit", "Side gate"], avoid=[],
                   features=["path_walkway"])
    assert r["statusCode"] == 200, r["body"]
    prefs = table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]["prefs"]
    assert prefs["side_use"] == "dog" and prefs["labels"]["side_use"] == "Dog run"
    assert "pet_toxic" in prefs["avoid"] and prefs["keep"] == ["AC unit", "Side gate"]
    assert prefs["labels"]["area"] == "Left side yard"
    assert area(home_of(cookies), "left")["versions"] == 1
    # Side keep items only for side yards.
    assert new_design(cookies, keep=["AC unit"])["statusCode"] == 400
    assert new_design(cookies, area="right", sideUse="pool")["statusCode"] == 400


def test_named_area(sent):  # noqa: F811
    cookies = sign_in(sent)
    assert new_design(cookies, area="other")["statusCode"] == 400
    r = new_design(cookies, area="other", areaLabel="  Pool   area ")
    assert r["statusCode"] == 200
    a = area(home_of(cookies), "other-pool-area")
    assert a["label"] == "Pool area" and a["kind"] == "other"


def test_side_yards_cost_less():
    big = {**GOOD_PREFS, "sqft": 1200}      # large enough to be above the smallest job we quote
    prefs = options.validate_prefs(big, [])
    side = options.validate_prefs({**big, "area": "left"}, [])
    assert estimate.compute(side)["high"] < estimate.compute(prefs)["high"]
    assert "side yard" in estimate.compute(side)["basis"]


GOOD_PREFS = {"area": "front", "sqft": 600, "style": "california_native", "budget": "5k_15k", "features": [],
              "lawn": "keep", "change": "balanced"}


# ---------- matching a connected area ----------

def test_match_needs_a_picked_connected_area(sent):  # noqa: F811
    cookies = sign_in(sent)
    r = new_design(cookies, area="left", match="front")
    assert r["statusCode"] == 400 and "no design yet" in body(r)["error"]
    front = body(new_design(cookies))["id"]
    _finish(front)
    homes.auto_pick(home_of(cookies)["id"], "front", front)
    r = new_design(cookies, area="left", match="front")
    assert r["statusCode"] == 200
    prefs = table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]["prefs"]
    assert prefs["match"] == {"area": "front", "label": "Front yard", "design": front}
    shown = body(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": body(r)["id"]}))
    assert shown["match"] == {"area": "front", "label": "Front yard"}


def test_guests_cannot_match(sent):  # noqa: F811
    _, r = guest_design(match="front")
    assert r["statusCode"] == 400


def png_bytes(color=(10, 120, 40)):
    buffer = io.BytesIO()
    Image.new("RGB", (600, 450), color).save(buffer, "JPEG")
    return buffer.getvalue()


def test_worker_matches_the_connected_area_and_picks(design):  # noqa: F811
    source_id = "c" * 32
    design["s3"].put_object(Bucket=BUCKET, Key=f"designs/{source_id}.jpg", Body=png_bytes())
    design["table"].put_item(Item={
        "pk": f"DESIGN#{source_id}", "owner": "u", "status": "done", "design_key": f"designs/{source_id}.jpg",
        "prefs": {"labels": {"style": "California native"}},
        "analysis": {"plants": [{"name": "Cleveland sage"}, {"name": "Deer grass"}],
                     "materials": ["Shredded bark mulch", "Steel edging"]}})
    design["table"].put_item(Item={"pk": "HOME#h1", "owner": "u", "name": "My home", "areas": {
        "front": {"kind": "front", "label": "Front yard", "versions": 1, "pick": source_id},
        "left": {"kind": "left", "label": "Left side yard", "versions": 1}}})
    prefs = item(design)["prefs"]
    prefs.update({"area": "left", "side_use": "utility", "match": {"area": "front", "label": "Front yard",
                                                                   "design": source_id}})
    prefs["labels"]["area"] = "Left side yard"
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"},
                                UpdateExpression="SET prefs = :p, home_id = :h, area_id = :a",
                                ExpressionAttributeValues={":p": prefs, ":h": "h1", ":a": "left"})
    run()
    plan_q = design["calls"]["plan"]
    assert "connects to the homeowner's Front yard" in plan_q and "Cleveland sage, Deer grass" in plan_q
    assert "Shredded bark mulch; Steel edging" in plan_q and options.SIDE_RULE in plan_q
    render = design["calls"]["renders"][0]
    assert "The SECOND image is the homeowner's finished Front yard design" in render["instruction"]
    assert len(render["extra"]) == 1 and render["extra"][0] == png_bytes()
    assert "a practical utility side yard" in render["instruction"] and options.SIDE_RULE in render["instruction"]
    done_item = item(design)
    assert done_item["quality"]["matched"] is True
    home = design["table"].get_item(Key={"pk": "HOME#h1"})["Item"]
    assert home["areas"]["left"]["pick"] == DESIGN_ID and home["areas"]["front"]["pick"] == source_id


def test_a_missing_match_source_still_designs(design):  # noqa: F811
    prefs = item(design)["prefs"]
    prefs["match"] = {"area": "front", "label": "Front yard", "design": "d" * 32}
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET prefs = :p",
                                ExpressionAttributeValues={":p": prefs})
    run()
    assert item(design)["status"] == "done"
    assert "finished Front yard design" not in design["calls"]["renders"][0]["instruction"]


def test_reference_is_the_third_image_when_the_area_is_marked():
    text = worker.gemini_instruction(options.validate_prefs(GOOD_PREFS, []), {}, marked=True, reference="Back yard")
    assert "The THIRD image is the homeowner's finished Back yard design" in text


# ---------- guests, photo check, counts ----------

def test_saved_guest_design_joins_the_home(sent):  # noqa: F811
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    done(design_id)
    guest_call("POST /api/auth/start", {"email": EMAIL, "agree": True}, cookies=cookies)
    query = dict(p.split("=", 1) for p in sent["links"][-1][1].split("?", 1)[1].split("&"))
    verified = guest_call("GET /api/auth/verify", query=query)
    user_cookies = [verified["cookies"][0].split(";")[0]]
    home = home_of(user_cookies)
    front = area(home, "front")
    assert front["versions"] == 1 and front["pick"]["id"] == design_id
    assert table().get_item(Key={"pk": email_id(EMAIL)})["Item"]["home_id"] == home["id"]


def test_photo_check_guesses_side_yards_and_counts_corner_lots(sent):  # noqa: F811
    out = photo_check.decide({**GOOD_CHECK, "area_guess": "side", "shows_side_yard": True})
    assert out["prefill"]["area"] == "side" and out["prefill"]["shows_side_yard"] is True
    sent["check"].update(shows_side_yard=True)
    from test_api import upload_and_check
    upload_and_check(sign_in(sent))
    totals = funnel.totals(table().scan()["Items"], 1)
    assert totals["photo_two_areas"] == 1


def test_next_area_events_are_counted_and_shown_in_admin(sent):  # noqa: F811
    for name in ("next_area_shown", "next_area_clicked"):
        assert call(api, "POST /api/event", {"name": name})["statusCode"] == 200
    from test_admin import call_admin
    status, summary = call_admin("GET /api/admin/summary")
    extras = [x["name"] for x in summary["funnel"]["extras"]]
    assert status == 200 and "next_area_shown" in extras and summary["funnel"]["7d"]["next_area_clicked"] == 1


@pytest.mark.parametrize("bad", [{"designId": "a" * 32}, {}])
def test_pick_needs_a_real_design(sent, bad):  # noqa: F811
    cookies = sign_in(sent)
    assert call(api, "POST /api/home/pick", bad, cookies=cookies)["statusCode"] == 400

