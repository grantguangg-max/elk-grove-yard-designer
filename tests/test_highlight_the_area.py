"""Photos with little open ground: the visitor highlights the area (ADR-0071)."""
import base64
import io
import json

import pytest
from conftest import BUCKET, GOOD_CHECK, PREFS, call
from PIL import Image, ImageDraw
from test_api import new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_worker import DESIGN_ID, GOOD_REVIEW, PLAN, design, item, run  # noqa: F401  (design is a fixture)

import ai
import api
import estimate
import options
import photo_check
import plan
import worker
from options import validate_prefs

STRIP = {**GOOD_CHECK, "yard_fraction": 0.1, "open_ground": True}                       # a home, little ground
PATIO = {**GOOD_CHECK, "is_yard": False, "other_ground": False, "open_ground": True}    # outdoors, all paved
KITCHEN = {**GOOD_CHECK, "is_yard": False, "other_ground": False, "open_ground": False, "reason_if_not": "It shows a kitchen."}


def mask_url(box=(100, 300, 400, 500), size=(800, 600)):
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle(box, fill=(255, 255, 255, 255))
    out = io.BytesIO()
    image.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


# ---------- the photo check ----------

def test_a_home_with_little_ground_can_be_highlighted():
    out = photo_check.decide(STRIP)
    assert out["verdict"] == "ask" and out["needs_area"] is True and "not_home" not in out


def test_a_paved_place_can_be_highlighted_and_its_size_is_not_guessed():
    out = photo_check.decide(PATIO)
    assert out["verdict"] == "ask" and out["needs_area"] is True and out["not_home"] is True
    assert out["prefill"]["sqft_low"] == out["prefill"]["sqft_high"] == 0


def test_a_workplace_with_a_small_strip_can_be_highlighted():
    out = photo_check.decide({**PATIO, "other_ground": True, "yard_fraction": 0.1})
    assert out["needs_area"] is True and out["not_home"] is True


@pytest.mark.parametrize("answer", [KITCHEN, {**KITCHEN, "open_ground": None}, {**STRIP, "open_ground": False}, {**PATIO, "open_ground": "true"}])
def test_nothing_to_plant_is_still_a_no(answer):
    assert photo_check.decide(answer)["verdict"] == "reject"


def test_a_photo_with_enough_ground_is_not_asked():
    assert "needs_area" not in photo_check.decide({**GOOD_CHECK, "open_ground": True})
    assert "needs_area" not in photo_check.decide({**PATIO, "other_ground": True})


# ---------- the API ----------

def _left(cookies):
    return json.loads(call(api, "GET /api/me", cookies=cookies)["body"])["designs_left_today"]


@pytest.mark.parametrize("form", [{}, {"anyway": True}, {"anyway": True, "route": "auto"}, {"anyway": True, "route": "mark"},
                                  {"route": "mark", "mask": mask_url()}, {"anyway": True, "route": "auto", "mask": mask_url()}])
def test_no_design_and_no_quota_without_the_yes_and_the_area(sent, form):
    sent["check"] = STRIP
    cookies = sign_in(sent)
    assert new_design(cookies, **form)["statusCode"] == 400
    assert _left(cookies) == 3


def test_highlighting_makes_the_design(sent):
    sent["check"] = PATIO
    cookies = sign_in(sent)
    made = new_design(cookies, anyway=True, route="mark", mask=mask_url(), keep=[])
    assert made["statusCode"] == 200, made["body"]
    d = json.loads(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": json.loads(made["body"])["id"]})["body"])
    assert d["prefs"]["highlighted"] is True and d["prefs"]["lawn"] == "no_lawn" and d["grass_sqft"] == 0
    assert d["mask_url"]
    me = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert "highlighted" not in me["last_prefs"] and _left(cookies) == 2


def test_paving_inside_the_highlight_is_not_taken_out_of_it(sent):
    from test_api import upload_and_check
    cookies = sign_in(sent)
    walk = [{"kind": "walk", "label": "patio", "points": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]}]
    _, checked = upload_and_check(cookies)
    photo = {"pk": "PHOTO#" + checked["photoId"], "size": "800x600", "area": walk, "check": {"needs_area": True}}
    fields = api._design_area(photo, {"route": "mark", "mask": mask_url()})
    assert float(fields["mask_coverage"]) > 0.1 and "keep_mask_key" not in fields


# ---------- the drawing ----------

def _highlight(design, mask=True):
    png = io.BytesIO()
    image = Image.new("L", (1024, 768), 0)
    ImageDraw.Draw(image).rectangle((100, 400, 500, 700), fill=255)
    image.save(png, "PNG")
    if mask:
        design["s3"].put_object(Bucket=BUCKET, Key="clean/masks/m.png", Body=png.getvalue())
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET prefs.highlighted = :t, mask_key = :m",
                                ExpressionAttributeValues={":t": True, ":m": "clean/masks/m.png"})


def test_the_planner_sees_the_area_and_it_is_drawn_once(design, monkeypatch):
    _highlight(design)
    seen = {}
    monkeypatch.setattr(worker, "_load_yard", lambda *a: pytest.fail("the outlines are not used"))

    def model(images, system, question, **kw):
        if system == worker.PLAN_SYSTEM:
            seen.update(images=len(images), question=question)
            return {**PLAN, "is_yard": False}
        return {**GOOD_REVIEW, "paving_preserved": False, "house_preserved": False}
    monkeypatch.setattr(ai, "ask_json", model)
    run()
    d = item(design)
    assert d["status"] == "done" and len(design["calls"]["renders"]) == 1
    assert seen["images"] == 2 and worker.HIGHLIGHT_PLAN in seen["question"]
    brief = design["calls"]["renders"][0]
    assert worker.HIGHLIGHT_RULE in brief["instruction"] and worker.AREA_RULE in brief["instruction"]
    assert options.NO_NEW_PAVING not in brief["instruction"] and brief["extra"]
    assert "paving_preserved" not in d["quality"]["failed"]


def test_only_the_highlighted_area_changes(design):
    _highlight(design)
    run()
    d = item(design)
    out = Image.open(io.BytesIO(design["s3"].get_object(Bucket=BUCKET, Key=d["design_key"])["Body"].read())).convert("RGB")
    before = Image.open(io.BytesIO(design["s3"].get_object(Bucket=BUCKET, Key=d["before_key"])["Body"].read())).convert("RGB")
    inside, outside = (out.width * 3 // 10, out.height * 7 // 10), (out.width * 9 // 10, out.height * 7 // 10)
    assert out.getpixel(inside)[0] > 150
    assert max(abs(a - b) for a, b in zip(out.getpixel(outside), before.getpixel(outside))) < 6


def test_a_lost_highlight_never_becomes_a_design_of_the_whole_photo(design):
    _highlight(design, mask=False)
    run()
    assert item(design)["status"] == "rejected" and design["calls"]["renders"] == []


def test_other_designs_are_planned_from_one_picture(design, monkeypatch):
    counts = []
    monkeypatch.setattr(ai, "ask_json", lambda images, system, q, **kw: (counts.append(len(images)), dict(PLAN))[1]
                        if system == worker.PLAN_SYSTEM else dict(GOOD_REVIEW))
    run()
    assert counts[0] == 1


# ---------- what they are told ----------

def test_the_notes_say_why():
    prefs = {**validate_prefs({**PREFS, "lawn": "no_lawn"}, ["Large oak tree"]), "highlighted": True}
    assert options.rough_reason(prefs) == "the photo shows little ground to plant"
    assert options.rough_reason({**prefs, "not_home": True}) == "the photo doesn't look like a home yard"
    assert options.rough_reason({}) == ""
    cost = estimate.compute(prefs)
    assert "without taking out any paving" in cost["note"] and "not a bid" in cost["note"]
    assert plan.rebate_status({"prefs": prefs, "estimate": cost, "analysis": {}}) is None
