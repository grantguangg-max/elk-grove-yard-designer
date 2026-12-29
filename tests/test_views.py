"""v21 (ADR-0021): views of one area, named areas' connections, and the whole-home plan."""
import io
import json

import pytest
from conftest import BUCKET, call
from PIL import Image, ImageDraw
from test_api import EMAIL, new_design, sent, sign_in, upload_and_check  # noqa: F401  (sent is a fixture)
from test_sharing import _done
from test_worker import DESIGN_ID, design, item, run  # noqa: F401  (fixtures)

import ai
import api
import emails
import funnel
import home_plan
import homes
import passes
import photo_check
import plan
from common import email_id, table


def body(r):
    return json.loads(r["body"])


def home_of(cookies):
    return body(call(api, "GET /api/home", cookies=cookies))["home"]


def area(home, aid):
    return next((a for a in home["areas"] if a["id"] == aid), None)


def scene(shift=0, bright=0, layout=0):
    """A yard-like test photo: sky, a house box and a lawn, with things moved by layout."""
    img = Image.new("RGB", (800, 600), (140 + bright, 180 + bright, 230))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 380, 800, 600], fill=(70 + bright, 140 + bright, 60))
    if layout == 0:
        d.rectangle([200 + shift, 150, 560 + shift, 380], fill=(200, 190 + bright, 170))
        d.rectangle([330 + shift, 260, 400 + shift, 380], fill=(90, 60, 40))
        d.ellipse([620 + shift, 120, 760 + shift, 300], fill=(40, 90, 40))
    else:
        d.ellipse([40, 100, 260, 360], fill=(40, 90, 40))
        d.rectangle([420, 220, 790, 380], fill=(120, 120, 130))
        d.rectangle([300, 400, 360, 600], fill=(180, 170, 150))
    buffer = io.BytesIO()
    img.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def design_with(cookies, photo=None, **change):
    _, checked = upload_and_check(cookies, photo=photo)
    from conftest import PREFS
    r = call(api, "POST /api/designs", {**PREFS, "photoId": checked["photoId"], **change}, cookies=cookies)
    return r, checked


# ---------- the module ----------

def test_a_v20_area_is_its_own_first_view():
    old = {"kind": "front", "label": "Front yard", "versions": 3, "pick": "a" * 32, "created_at": 5}
    views = homes.views_of(old)
    assert [v["id"] for v in views] == ["v1"] and views[0]["versions"] == 3 and views[0]["pick"] == "a" * 32
    assert homes.new_view_id(old) == "v2" and homes.main_view(old)["id"] == "v1"
    two = {**old, "views": {"v3": {"label": "By the porch", "versions": 1, "created_at": 9},
                            "v2": {"label": "Right", "versions": 2, "pick": "b" * 32, "created_at": 7}}}
    assert [v["id"] for v in homes.views_of(two)] == ["v1", "v2", "v3"] and homes.new_view_id(two) == "v4"
    assert homes.main_view({**two, "pick": None})["id"] == "v2"


def test_named_areas_choose_what_they_connect_to():
    home = {"areas": {"front": {"kind": "front", "created_at": 1}, "other-pool": {"kind": "other", "connects": ["back"],
                                                                                  "created_at": 2},
                      "other-patio": {"kind": "other", "connects": ["front"], "created_at": 3}}}
    assert homes.connects_to("other-pool", home) == ["back"]
    assert homes.connects_to("front", home) == ["left", "right", "strip", "other-patio"]
    assert homes.connects_to("back", home) == ["left", "right", "other-pool"]
    assert homes.connects_to("other-new", home) == [] and homes.connects_to("left") == ["front", "back"]


def test_photo_fingerprints_tell_the_same_spot_from_another_view():
    same = photo_check.look(scene())
    assert len(same) == 16 and photo_check.look(scene()) == same
    near = homes.look_distance(same, photo_check.look(scene(shift=12, bright=8)))
    far = homes.look_distance(same, photo_check.look(scene(layout=1)))
    assert near <= homes.LOOK_MATCH < far
    assert photo_check.look(b"not a jpeg") is None and homes.look_distance("zz", same) == 64


def test_guess_view_picks_the_closest_picked_view():
    a, b = photo_check.look(scene()), photo_check.look(scene(layout=1))
    home = {"areas": {"front": {"kind": "front", "versions": 1, "pick": "p1", "look": a, "created_at": 1,
                                "views": {"v2": {"label": "Right", "versions": 1, "pick": "p2", "look": b,
                                                 "created_at": 2}}}}}
    assert homes.guess_view(home, photo_check.look(scene(shift=8))) == {"area": "front", "view": "v1"}
    assert homes.guess_view(home, b) == {"area": "front", "view": "v2"}
    assert homes.guess_view(home, None) is None


# ---------- views through the API ----------

def test_a_second_photo_becomes_a_named_view(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    first = body(new_design(cookies))["id"]
    _done(first)
    home = home_of(cookies)
    homes.auto_pick(home["id"], "front", first)
    # No name for the new view: refused, nothing counted.
    r, _ = design_with(cookies, view="new", viewLabel=" ")
    assert r["statusCode"] == 400 and "name this view" in body(r)["error"]
    r, _ = design_with(cookies, view="new", viewLabel="Right of the  driveway", firstViewLabel="Left of the driveway",
                       match="front", matchView="v1")
    assert r["statusCode"] == 200, r["body"]
    saved = table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]
    assert saved["view_id"] == "v2" and saved["area_id"] == "front"
    assert saved["prefs"]["match"] == {"area": "front", "label": "Front yard", "design": first, "within": True,
                                       "view": "v1", "view_label": ""}
    front = area(home_of(cookies), "front")
    assert [(v["id"], v["label"], v["versions"]) for v in front["views"]] == [
        ("v1", "Left of the driveway", 1), ("v2", "Right of the driveway", 1)]
    assert front["versions"] == 2 and front["pick"]["id"] == first
    shown = body(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": body(r)["id"]}))
    assert shown["view_id"] == "v2" and shown["match"]["within"] is True and shown["match"]["view"] == "v1"
    # The same name again goes to the same view; a version of it keeps the view.
    r, _ = design_with(cookies, view="new", viewLabel="right of the driveway")
    assert table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]["view_id"] == "v2"
    _done(body(r)["id"])
    variant = body(call(api, "POST /api/designs/{id}/variant", cookies=cookies, path={"id": body(r)["id"]}))["id"]
    assert table().get_item(Key={"pk": f"DESIGN#{variant}"})["Item"]["view_id"] == "v2"
    assert [v["versions"] for v in area(home_of(cookies), "front")["views"]] == [1, 3]
    assert funnel.totals(table().scan()["Items"], 1)["view_added"] == 1


def test_requests_without_a_view_go_to_the_first_view(sent):  # noqa: F811
    cookies = sign_in(sent)
    body(new_design(cookies))
    r = new_design(cookies)  # a page cached from v20 sends no view
    assert table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]["view_id"] == "v1"
    r = new_design(cookies, view="v7")  # unknown view
    assert table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]["view_id"] == "v1"
    assert [v["versions"] for v in area(home_of(cookies), "front")["views"]] == [3]


def test_an_area_holds_four_views(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    new_design(cookies)
    for n in range(2, 5):
        assert design_with(cookies, view="new", viewLabel=f"Spot {n}")[0]["statusCode"] == 200
    r, _ = design_with(cookies, view="new", viewLabel="Spot 5")
    assert r["statusCode"] == 400 and "up to 4 views" in body(r)["error"]
    assert len(area(home_of(cookies), "front")["views"]) == 4


def test_matching_another_view_needs_a_picked_one(sent):  # noqa: F811
    cookies = sign_in(sent)
    new_design(cookies)  # v1, not finished
    r, _ = design_with(cookies, view="new", viewLabel="Porch", match="front")
    assert r["statusCode"] == 400 and "other view has no design yet" in body(r)["error"]


def test_each_view_has_its_own_pick(sent):  # noqa: F811
    cookies = sign_in(sent)
    first = body(new_design(cookies))["id"]
    _done(first)
    r, _ = design_with(cookies, view="new", viewLabel="Porch")
    second = body(r)["id"]
    _done(second)
    assert call(api, "POST /api/home/pick", {"designId": second}, cookies=cookies)["statusCode"] == 200
    front = area(home_of(cookies), "front")
    assert front["views"][0]["pick"] is None and front["views"][1]["pick"]["id"] == second
    assert front["pick"]["id"] == second  # the area's main pick: its first view with one
    assert call(api, "POST /api/home/pick", {"designId": first}, cookies=cookies)["statusCode"] == 200
    front = area(home_of(cookies), "front")
    assert front["pick"]["id"] == first and front["views"][1]["pick"]["id"] == second


def test_photo_check_guesses_the_view(sent):  # noqa: F811
    cookies = sign_in(sent)
    _, checked = upload_and_check(cookies)
    assert checked["view_guess"] is None  # no home yet
    r, _ = design_with(cookies, photo=scene())
    first = body(r)["id"]
    _done(first)
    look = table().get_item(Key={"pk": f"DESIGN#{first}"})["Item"]["look"]
    assert look == photo_check.look(photo_check.clean(scene())[0])
    assert call(api, "POST /api/home/pick", {"designId": first}, cookies=cookies)["statusCode"] == 200
    _, again = upload_and_check(cookies, photo=scene(shift=10))
    assert again["view_guess"] == {"area": "front", "view": "v1"}
    _, other = upload_and_check(cookies, photo=scene(layout=1))
    assert other["view_guess"] is None
    shown = body(call(api, "GET /api/photos/{id}", cookies=cookies, path={"id": again["photoId"]}))
    assert shown["view_guess"] == {"area": "front", "view": "v1"}


def test_a_named_area_connects_to_the_front(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    front = body(new_design(cookies))["id"]
    _done(front)
    homes.auto_pick(home_of(cookies)["id"], "front", front)
    r = new_design(cookies, area="other", areaLabel="Patio", connectsTo="front", match="front")
    assert r["statusCode"] == 200, r["body"]
    home = home_of(cookies)
    assert area(home, "other-patio")["connects_to"] == ["front"]
    assert "other-patio" in area(home, "front")["connects_to"]
    new_design(cookies, area="other", areaLabel="Patio", connectsTo="none")
    assert area(home_of(cookies), "other-patio")["connects_to"] == []
    new_design(cookies, area="other", areaLabel="Patio", connectsTo="garage")  # unknown: unchanged
    assert area(home_of(cookies), "other-patio")["connects_to"] == []


# ---------- the worker ----------

def test_worker_matches_another_view_and_picks_that_view(design):  # noqa: F811
    source_id = "c" * 32
    buffer = io.BytesIO()
    Image.new("RGB", (600, 450), (10, 120, 40)).save(buffer, "JPEG")
    design["s3"].put_object(Bucket=BUCKET, Key=f"designs/{source_id}.jpg", Body=buffer.getvalue())
    design["table"].put_item(Item={
        "pk": f"DESIGN#{source_id}", "owner": "u", "status": "done", "design_key": f"designs/{source_id}.jpg",
        "prefs": {"labels": {"style": "California native"}},
        "analysis": {"plants": [{"name": "Cleveland sage"}], "materials": ["Decomposed granite path"]}})
    design["table"].put_item(Item={"pk": "HOME#h1", "owner": "u", "name": "My home", "areas": {
        "front": {"kind": "front", "label": "Front yard", "versions": 1, "pick": source_id, "view_label": "Left",
                  "views": {"v2": {"label": "Right", "versions": 1, "created_at": 1}}}}})
    prefs = item(design)["prefs"]
    prefs["match"] = {"area": "front", "label": "Front yard", "design": source_id, "within": True, "view": "v1",
                      "view_label": "Left"}
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"},
                                UpdateExpression="SET prefs = :p, home_id = :h, area_id = :a, view_id = :v, look = :l",
                                ExpressionAttributeValues={":p": prefs, ":h": "h1", ":a": "front", ":v": "v2",
                                                           ":l": "00ff00ff00ff00ff"})
    run()
    plan_q = design["calls"]["plan"]
    assert "another view of the homeowner's Front yard" in plan_q and "Another view (Left)" in plan_q
    assert "Cleveland sage" in plan_q and "connects to the homeowner's" not in plan_q
    instruction = design["calls"]["renders"][0]["instruction"]
    assert "another view of this same Front yard" in instruction and "which this area connects to" not in instruction
    home = design["table"].get_item(Key={"pk": "HOME#h1"})["Item"]["areas"]["front"]
    assert home["pick"] == source_id and home["views"]["v2"]["pick"] == DESIGN_ID
    assert home["views"]["v2"]["look"] == "00ff00ff00ff00ff"


# ---------- the whole-home plan ----------

SHOP = {"plants": [{"name": "Manzanita", "botanical_name": "Arctostaphylos", "quantity": 5, "container": "5 gallon",
                    "mature_width_ft": 6, "where": "front bed"}],
        "materials": [{"item": "Bark mulch, 3 inches", "quantity": 2.5, "unit": "cubic yards"}], "tips": []}


@pytest.fixture
def model(monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "ask_json", lambda images, system, q, **kw: calls.append(q) or SHOP)
    return calls


def _home_with_views(sent, monkeypatch, back=True):
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    passes.grant(user_pk=email_id(EMAIL), pass_days=30)
    ids = [body(new_design(cookies, sqft=2000))["id"]]
    ids.append(body(design_with(cookies, view="new", viewLabel="Right of the driveway", sqft=2000)[0])["id"])
    if back:
        ids.append(body(new_design(cookies, area="back", sqft=800, lawn="keep"))["id"])
    for design_id in ids:
        _done(design_id)
        assert call(api, "POST /api/home/pick", {"designId": design_id}, cookies=cookies)["statusCode"] == 200
    return cookies, ids


def test_whole_home_plan_needs_the_pass(sent, model):  # noqa: F811
    cookies = sign_in(sent)
    _done(body(new_design(cookies))["id"])
    r = call(api, "GET /api/home/plan", cookies=cookies)
    assert r["statusCode"] == 402 and body(r)["needsPass"] is True


def test_whole_home_plan_adds_up_views_areas_and_the_rebate(sent, model, monkeypatch):  # noqa: F811
    cookies, ids = _home_with_views(sent, monkeypatch)
    r = call(api, "GET /api/home/plan", cookies=cookies)
    assert r["statusCode"] == 200, r["body"]
    p = body(r)
    assert len(model) == 3 and p["pending"] == []  # one shopping list per pick, made once
    front, back = p["areas"]
    assert [v["label"] for v in front["views"]] == ["", "Right of the driveway"] and front["low"] == 22000
    # ADR-0057: each design's list is sized to its own beds; the home's list adds those up.
    each = [json.loads(call(api, "GET /api/designs/{id}/plan", cookies=cookies, path={"id": i})["body"])["shopping"] for i in ids]
    qty = [s["plants"][0]["quantity"] for s in each]
    assert qty[0] == qty[1] > qty[2] > 0
    assert front["plants"] == [{"name": "Manzanita", "by_view": {"v1": qty[0], "v2": qty[1]}, "total": qty[0] + qty[1]}]
    assert p["total"] == {"low": 33000, "high": 81000, "sqft": 4800, "areas": 2, "views": 3}
    assert p["shopping"] == [{"name": "Manzanita", "botanical_name": "Arctostaphylos", "container": "5 gallon",
                              "quantity": sum(qty), "water": "very low", "where": ["Front yard", "Back yard"]}]
    assert p["materials"] == [{"item": "Bark mulch, 3 inches", "unit": "cubic yards", "quantity": sum(s["materials"][0]["quantity"] for s in each),
                               "where": ["Front yard", "Back yard"]}]
    reb = p["rebate"]
    # Two front views replacing their lawn: 2,400 sq ft, worth $6,000, capped once at $5,000.
    assert reb["grass_sqft"] == 2400 and reb["estimate"] == 5000 and reb["capped"] is True
    assert [a["label"] for a in reb["areas"]] == ["Front yard"] and reb["areas"][0]["plants"] == qty[0] + qty[1]
    assert reb["checks"][0]["ok"] is True and "Front yard: about" in reb["checks"][0]["detail"]
    assert front["views"][1]["after_url"] and front["views"][1]["before_url"]
    call(api, "GET /api/home/plan", cookies=cookies)
    assert len(model) == 3  # saved
    assert funnel.totals(table().scan()["Items"], 1)["home_plan"] == 1


def test_whole_home_plan_makes_four_lists_at_a_time(sent, model, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    passes.grant(user_pk=email_id(EMAIL), pass_days=30)
    for kind in ("front", "back", "left", "right", "strip"):
        design_id = body(new_design(cookies, area=kind, keep=[], sideUse="path") if kind in ("left", "right")
                         else new_design(cookies, area=kind, keep=[]))["id"]
        _done(design_id)
        call(api, "POST /api/home/pick", {"designId": design_id}, cookies=cookies)
    first = body(call(api, "GET /api/home/plan", cookies=cookies))
    assert len(model) == 4 and first["pending"] == ["Parkway strip"]
    second = body(call(api, "GET /api/home/plan", cookies=cookies))
    assert len(model) == 5 and second["pending"] == [] and second["total"]["areas"] == 5


def test_a_failed_list_is_pending_not_an_error(sent, monkeypatch):  # noqa: F811
    cookies, _ = _home_with_views(sent, monkeypatch, back=False)
    monkeypatch.setattr(plan, "make_list", lambda d: (_ for _ in ()).throw(ValueError("bad answer")))
    r = call(api, "GET /api/home/plan", cookies=cookies)
    assert r["statusCode"] == 200 and body(r)["pending"] == ["Front yard · First view", "Front yard · Right of the driveway"]


# ---------- one quote request for the whole home ----------

QUOTE = {"name": "Pat Lee", "zip": "95757", "timeline": "3-6 months", "matchMe": True, "consent": True, "notes": "Phase it"}


def test_whole_home_quote_sends_every_view_once_a_month(sent, model, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(emails, "home_quote_request",
                        lambda to, partner, req, views, total, files, reply_to: got.append((to, req, views, total, files)))
    cookies, ids = _home_with_views(sent, monkeypatch)
    r = call(api, "POST /api/home/quote", {**QUOTE, "consent": False}, cookies=cookies)
    assert r["statusCode"] == 400
    r = call(api, "POST /api/home/quote", QUOTE, cookies=cookies)
    assert r["statusCode"] == 200 and body(r) == {"ok": True, "views": 3, "of": 3}
    to, req, views, total, files = got[0]
    assert [v["name"] for v in views] == ["Front yard · First view", "Front yard · Right of the driveway", "Back yard"]
    assert len(files) == 6 and files[0][0] == "1-front-yard-first-view-photo.jpg" and req["match_me"] is True
    assert "photos, these designs" in req["consent_text"] and sent["confirmations"] == [EMAIL.lower()]
    saved = table().get_item(Key={"pk": f"HOME#{home_of(cookies)['id']}"})["Item"]
    assert saved["quote"]["designs"] == ids
    again = call(api, "POST /api/home/quote", QUOTE, cookies=cookies)
    assert again["statusCode"] == 400 and "last 30 days" in body(again)["error"]
    assert body(call(api, "GET /api/home/plan", cookies=cookies))["quote_at"] == int(saved["quote_at"])
    assert funnel.totals(table().scan()["Items"], 1)["home_quote"] == 1


def test_whole_home_quote_needs_the_pass(sent):  # noqa: F811
    cookies = sign_in(sent)
    r = call(api, "POST /api/home/quote", QUOTE, cookies=cookies)
    assert r["statusCode"] == 400 and "Project Pass" in body(r)["error"]


def test_whole_home_quote_email_lists_every_area(monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://yardviz.com")
    out = []
    monkeypatch.setattr(emails, "send_with_attachments", lambda to, subject, text, html, files, reply_to=None:
                        out.append((subject, text, html, files)))
    d = {"estimate": {"low": 4000, "high": 8500},
         "prefs": {"sqft": 700, "keep": ["Oak tree"], "labels": {"style": "California native", "budget": "$5k-15k"}}}
    req = {"name": "Pat", "email": "p@example.com", "zip": "95757", "partner_names": "", "notes": ""}
    views = [{"name": "Front yard · Left", "design": d}, {"name": "Back yard", "design": d}]
    emails.home_quote_request("x@example.com", "Green Co", req, views, 8, [("a.jpg", b"1", "jpeg")], "p@example.com")
    subject, text, html, files = out[0]
    assert subject == "Quote request: 2 areas of a home in 95757 (YardViz)"
    assert "1. Front yard · Left: California native, about 700 sq ft, budget $5k-15k, ballpark $4,000-$8,500" in text
    assert "keep: Oak tree" in text and "$8,000-$17,000" in text and "first 2 are attached" in text
    assert "Hi Green Co," in html and files == [("a.jpg", b"1", "jpeg")]


def test_quote_views_names_views_only_when_an_area_has_several():
    home = {"areas": {"front": {"label": "Front yard", "versions": 1, "pick": "a", "view_label": "Left", "created_at": 1,
                                "views": {"v2": {"label": "Right", "versions": 1, "pick": "b", "created_at": 2}}},
                      "back": {"label": "Back yard", "versions": 1, "pick": "c", "created_at": 3}}}
    picks = {k: {"pk": f"DESIGN#{k}"} for k in "abc"}
    views, total = home_plan.quote_views(home, picks)
    assert [n for n, _ in views] == ["Front yard · Left", "Front yard · Right", "Back yard"] and total == 3


def test_saved_guest_design_has_its_fingerprint_on_the_pick(sent):  # noqa: F811
    from test_guests import body_of, done, guest_call, guest_design
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    done(design_id)
    look = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"].get("look")
    guest_call("POST /api/auth/start", {"email": EMAIL, "agree": True}, cookies=cookies)
    query = dict(p.split("=", 1) for p in sent["links"][-1][1].split("?", 1)[1].split("&"))
    verified = guest_call("GET /api/auth/verify", query=query)
    user = table().get_item(Key={"pk": email_id(EMAIL)})["Item"]
    saved = table().get_item(Key={"pk": f"HOME#{user['home_id']}"})["Item"]["areas"]["front"]
    assert saved["pick"] == design_id and saved.get("look") == look and verified["statusCode"] == 302


def test_whole_home_quote_skips_a_missing_photo(sent, model, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(emails, "home_quote_request",
                        lambda to, partner, req, views, total, files, reply_to: got.append(files))
    cookies, ids = _home_with_views(sent, monkeypatch, back=False)
    import boto3
    from conftest import REGION
    boto3.client("s3", region_name=REGION).delete_object(Bucket=BUCKET, Key=f"designs/{ids[0]}-before.jpg")
    r = call(api, "POST /api/home/quote", QUOTE, cookies=cookies)
    assert r["statusCode"] == 200 and [f[0] for f in got[0]] == [
        "1-front-yard-first-view-design.jpg", "2-front-yard-right-of-the-driveway-photo.jpg",
        "2-front-yard-right-of-the-driveway-design.jpg"]


# ---------- v21.1 ----------

def test_a_named_area_showing_the_front_gets_the_entry_walk(sent):  # noqa: F811
    import options
    cookies = sign_in(sent)
    r = new_design(cookies, area="other", areaLabel="Front yard side", features=["path_walkway"])
    prefs = table().get_item(Key={"pk": f"DESIGN#{body(r)['id']}"})["Item"]["prefs"]
    assert prefs["photo_area"] == "front"  # what the photo check saw
    assert options.walkway_line(prefs).startswith("Entry walk:")
    assert "Front yard side (the photo shows the front of the house)" in options.describe(prefs)
    front = table().get_item(Key={"pk": f"DESIGN#{body(new_design(cookies))['id']}"})["Item"]["prefs"]
    assert "photo_area" not in front
    assert "photo_area" not in table().get_item(Key={"pk": email_id(EMAIL)})["Item"]["last_prefs"]


def test_path_kind_trusts_the_homeowner_except_for_named_areas():
    import options
    base = {"features": ["path_walkway"], "photo_area": "front"}
    assert options.walkway_line({**base, "area": "other"}).startswith("Entry walk:")
    assert options.walkway_line({**base, "area": "back"}).startswith("Path: a 3 to 4 ft wide path from the back door")
    assert "full length of the side yard" in options.walkway_line({**base, "area": "left"})
    assert "full length of the side yard" in options.walkway_line({**base, "area": "other", "photo_area": "side"})
    assert options.walkway_line({"features": ["path_walkway"], "area": "other"}).startswith("Path: a 3 to 4 ft")


def test_water_only_counts_for_the_rebate_when_checked():
    import worker
    approved = {"id": "x-malus", "name": "Apple Tree", "water": "LO"}
    typed = {"id": "x-loquat", "name": "Loquat", "water": "U"}
    out = worker.public_plan({"plants": [{"name": "Toyon", "water": "low"}, {"name": "Mystery shrub", "water": "low"},
                                         {"name": "Apple Tree (Malus domestica)", "water": "low"},
                                         {"name": "Loquat", "water": "low"}]},
                             {"avoid": [], "uses": [], "plants": [approved, typed]})
    by = {p["name"]: p for p in out["plants"]}
    assert by["Toyon"]["water_checked"] is True and by["Toyon"]["water_source"] == "WUCOLS"
    assert by["Mystery shrub"]["water"] == "low" and by["Mystery shrub"]["water_checked"] is False
    assert by["Apple Tree"]["water_checked"] is True  # a typed plant approved with a WUCOLS rating
    assert by["Loquat"]["water_checked"] is False
    design = {"prefs": {"sqft": 1000, "lawn": "replace_all", "features": []}, "analysis": out}
    shop = {"plants": [{"name": n, "quantity": 5, "mature_width_ft": 4} for n in ("Toyon", "Mystery shrub", "Loquat")]}
    reb = plan.rebate(design, shop)
    rows = {w["name"]: w for w in reb["worksheet"]}
    assert rows["Toyon"]["eligible"] and not rows["Mystery shrub"]["eligible"] and rows["Mystery shrub"]["unchecked"]
    water = reb["checks"][2]
    assert water["ok"] is False and "couldn't confirm the water use of Mystery shrub, Loquat" in water["detail"]
    assert "Swap these plants" not in water["detail"]
    # Designs made before v21.1 don't say, and count as before.
    old = {"prefs": design["prefs"], "analysis": {"plants": [{"name": "Mystery shrub", "water": "low"}]}}
    assert plan.rebate(old, {"plants": shop["plants"][1:2]})["worksheet"][0]["eligible"] is True


def test_rename_a_view(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    new_design(cookies)
    design_with(cookies, view="new", viewLabel="Porch")
    ok = call(api, "POST /api/home/view", {"area": "front", "view": "v1", "label": " Left of  the driveway "}, cookies=cookies)
    assert ok["statusCode"] == 200 and body(ok)["label"] == "Left of the driveway"
    assert call(api, "POST /api/home/view", {"area": "front", "view": "v2", "label": "By the porch"},
                cookies=cookies)["statusCode"] == 200
    assert [v["label"] for v in area(home_of(cookies), "front")["views"]] == ["Left of the driveway", "By the porch"]
    same = call(api, "POST /api/home/view", {"area": "front", "view": "v2", "label": "left of the driveway"}, cookies=cookies)
    assert same["statusCode"] == 400 and "already has that name" in body(same)["error"]
    for bad in ({"area": "front", "view": "v2", "label": "x"}, {"area": "front", "view": "v9", "label": "Side"},
                {"area": "back", "view": "v1", "label": "Side"}):
        assert call(api, "POST /api/home/view", bad, cookies=cookies)["statusCode"] == 400
    other = sign_in(sent, "someone@example.com")
    assert call(api, "POST /api/home/view", {"area": "front", "view": "v1", "label": "Mine"},
                cookies=other)["statusCode"] == 400
