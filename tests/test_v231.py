"""v23.1 (ADR-0025): walks kept, nothing but landscaping added, matching follows the style."""
import io

import boto3
from conftest import BUCKET, PREFS, REGION
from PIL import Image
from test_api import _finish, new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_area import _design, mask_data_url, sample_photo  # noqa: F401  (sample_photo is a fixture)
from test_guests import body_of
from test_home import body, home_of
from test_worker import DESIGN_ID, GOOD_REVIEW, design, item, run  # noqa: F401  (fixtures)

import area
import gemini
import homes
import options
import worker
from common import table

WALK = {"label": "walk from the driveway to the front door", "kind": "walk", "id": "w1",
        "points": [[560, 600], [700, 600], [700, 640], [560, 640]]}


# ---------- walks ----------

def test_walks_are_their_own_kind():
    items = [
        {"box_2d": [500, 0, 1000, 1000], "mask": [[500, 0], [500, 1000], [1000, 1000]], "label": "lawn", "kind": "area"},
        {"box_2d": [300, 600, 600, 800], "mask": [[300, 600], [300, 800], [600, 800]], "label": "shrub", "kind": "plant"},
        {"box_2d": [600, 560, 640, 700], "mask": [[600, 560], [600, 700], [640, 700], [640, 560]],
         "label": "walk to the door", "kind": "walk"},
        {"box_2d": [0, 0, 10, 10], "label": "odd", "kind": "pond"},
    ]
    out = area.clean_polygons(items)
    assert [(o["kind"], o["id"]) for o in out] == [("area", "a1"), ("plant", "p1"), ("walk", "w1"), ("area", "a2")]
    areas, plants = area.split(out)
    assert [a["label"] for a in areas] == ["lawn", "odd"] and [p["label"] for p in plants] == ["shrub"]
    assert [w["label"] for w in area.walks(out)] == ["walk to the door"]
    assert area.walks([{"label": "old", "points": [[0, 0], [1, 0], [1, 1]]}]) == []
    assert "walk" in gemini.SEGMENT_SCHEMA["items"]["properties"]["kind"]["enum"]
    assert 'Kind "walk"' in gemini.SEGMENT_PROMPT


def test_walk_mask_is_pulled_in_from_a_loose_outline():
    full = area.from_polygons([WALK["points"]], 1024, 768)
    shrunk = area.walk_mask([WALK["points"]], 1024, 768)
    assert 0 < area.coverage(shrunk) < area.coverage(full)
    assert shrunk.getpixel((645, 476)) == 255          # the middle of the walk
    assert shrunk.getpixel((574, 462)) == 0            # its very edge is left to the design


def _with_walk(photo_id):
    photo = table().get_item(Key={"pk": f"PHOTO#{photo_id}"})["Item"]
    saved = photo.get("area") or photo["check"]["area_suggestion"]
    table().update_item(Key={"pk": f"PHOTO#{photo_id}"}, UpdateExpression="SET #a = :a",
                        ExpressionAttributeNames={"#a": "area"}, ExpressionAttributeValues={":a": list(saved) + [WALK]})


def _mask(key):
    s3 = boto3.client("s3", region_name=REGION)
    return Image.open(io.BytesIO(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()))


def test_auto_route_keeps_the_walks_even_with_every_plant_replaced(sample_photo):  # noqa: F811
    cookies, photo_id = sample_photo
    _with_walk(photo_id)
    response = _design(cookies, photo_id, route="auto", replace=["p1", "p2", "p3", "p4"])
    assert response["statusCode"] == 200, response["body"]
    stored = table().get_item(Key={"pk": f"DESIGN#{body_of(response)['id']}"})["Item"]
    assert stored["walk_labels"] == ["walk from the driveway to the front door"]
    keep = _mask(stored["keep_mask_key"])
    x, y = int(0.63 * keep.width), int(0.62 * keep.height)
    assert keep.getpixel((x, y)) == 255


def test_mark_route_cuts_the_walks_out_of_the_marked_area(sample_photo):  # noqa: F811
    cookies, photo_id = sample_photo
    _with_walk(photo_id)
    response = _design(cookies, photo_id, route="mark", replace=["p1"], mask=mask_data_url(1024, 768, (0, 400, 1024, 768)))
    assert response["statusCode"] == 200, response["body"]
    stored = table().get_item(Key={"pk": f"DESIGN#{body_of(response)['id']}"})["Item"]
    marked = _mask(stored["mask_key"])
    x, y = int(0.63 * marked.width), int(0.62 * marked.height)
    assert marked.getpixel((x, y)) == 0                         # the walk is not redesigned
    assert marked.getpixel((int(0.2 * marked.width), int(0.9 * marked.height))) == 255


def test_the_brief_names_the_walks(design):  # noqa: F811
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET walk_labels = :w",
                                ExpressionAttributeValues={":w": ["walk from the driveway to the front door"]})
    run()
    brief = design["calls"]["renders"][0]["instruction"]
    assert "these walks, uncovered and in the same material: walk from the driveway to the front door" in brief


# ---------- landscaping only ----------

def test_the_brief_adds_only_landscaping_and_shows_every_feature(design):  # noqa: F811
    run()
    brief = design["calls"]["renders"][0]["instruction"]
    assert options.nothing_else(item(design)["prefs"]) in brief and "utility boxes, meters" in brief
    prefs = item(design)["prefs"]
    shown = [options.FEATURES[f]["prompt"] for f in prefs["features"] if options.FEATURES[f]["prompt"]]
    if shown:
        assert "Each of these is clearly visible: " + "; ".join(shown) in brief
    review = design["calls"]["reviews"][0]
    assert '"added_objects"' in review and "utility box" in review
    plan = design["calls"]["plan"]
    assert options.CURB_RULE in plan and "Every feature the homeowner asked for gets its own zone" in plan


def test_added_objects_fail_the_review_and_retry():
    good = {**GOOD_REVIEW, "garage_preserved": True, "hidden_revealed": False}
    added = {**good, "added_objects": True, "issues": "a green utility box at the left edge"}
    assert worker.passed(good) and not worker.passed(added)
    assert worker.score(good) > worker.score(added)
    assert worker.friendly_note(added) == "Something that isn't part of the garden may have been added."
    emphasis = worker.retry_emphasis(added, {"labels": {"style": "Modern low-maintenance"}})
    assert "not part of the garden" in emphasis and "utility box" in emphasis
    assert options.ADD_ONLY_LANDSCAPING in emphasis


def test_the_review_allows_features_that_were_asked_for(design):  # noqa: F811
    # v26.2: the reviewer names what was added; the code knows what was asked for (options.truly_added).
    design["calls"]["review_answers"] = [{**GOOD_REVIEW, "added_objects": ["garden path", "three boulders"]}]
    run()
    assert "a JSON list that names each object" in design["calls"]["reviews"][0]
    assert item(design)["quality"]["passed"] is True and item(design)["quality"]["renders"] == 1


def test_modern_style_says_what_to_avoid():
    prefs = options.validate_prefs({**PREFS, "style": "modern_low_maintenance"}, ["Large oak tree"])
    brief = worker.gemini_instruction(prefs, {})
    assert "Avoid clusters of boulders, mixed flower borders" in brief
    assert "For this style, avoid clusters of boulders" in worker.design_rules("modern_low_maintenance")
    assert "avoid" not in worker.design_rules("pollinator_cottage").split("\n")[-1].lower()


def test_reference_rules_take_only_plants_and_materials():
    assert "any object" in worker.REFERENCE_RULE
    assert "Take only its plants and materials" in worker.VIEW_REFERENCE_RULE and "any object" in worker.VIEW_REFERENCE_RULE


# ---------- matching follows the style ----------

def test_matching_is_skipped_for_a_different_style(sent, capsys):  # noqa: F811
    cookies = sign_in(sent)
    front = body(new_design(cookies))["id"]
    _finish(front)
    homes.auto_pick(home_of(cookies)["id"], "front", front)
    same = new_design(cookies, area="left", match="front")
    assert same["statusCode"] == 200
    assert table().get_item(Key={"pk": f"DESIGN#{body(same)['id']}"})["Item"]["prefs"]["match"]["design"] == front
    other = new_design(cookies, area="right", match="front", style="modern_low_maintenance")
    assert other["statusCode"] == 200
    assert "match" not in table().get_item(Key={"pk": f"DESIGN#{body(other)['id']}"})["Item"]["prefs"]
    assert '"reason": "different_style"' in capsys.readouterr().out


def test_requested_visible_features_must_be_drawn():
    prefs = options.validate_prefs({**PREFS, "features": ["vegetable_beds", "drip_irrigation", "lighting"]},
                                   ["Large oak tree"])
    brief = worker.gemini_instruction(prefs, {})
    line = brief.split("Each of these is clearly visible: ")[1].split(".")[0]
    assert "raised wooden vegetable beds" in line and "subtle landscape path lighting" in line
    assert "drip" not in line
    none = options.validate_prefs({**PREFS, "features": ["drip_irrigation"]}, ["Large oak tree"])
    assert "Each of these is clearly visible" not in worker.gemini_instruction(none, {})


def test_outlines_saved_before_walks_are_asked_for_again_once(sent, monkeypatch):  # noqa: F811
    from conftest import make_jpeg
    from test_guests import guest_call
    upload = guest_call("POST /api/uploads", {"agree": True})
    cookies = [upload["cookies"][0].split(";")[0]]
    key = body_of(upload)["key"]
    boto3.client("s3", region_name=REGION).put_object(Bucket=BUCKET, Key=key, Body=make_jpeg(), ContentType="image/jpeg")
    photo_id = body_of(guest_call("POST /api/photos/check", {"key": key}, cookies=cookies))["photoId"]
    table().update_item(Key={"pk": f"PHOTO#{photo_id}"}, UpdateExpression="SET area = :a", ExpressionAttributeValues={
        ":a": [{"label": "lawn", "kind": "area", "id": "a1", "points": [[0, 600], [1000, 600], [1000, 1000]]}]})
    asked = []

    def fake_segment(photo, timeout=22):
        asked.append(1)
        return [{"box_2d": [600, 0, 1000, 1000], "mask": [[600, 0], [600, 1000], [1000, 1000]], "label": "lawn", "kind": "area"},
                {"box_2d": [600, 560, 640, 700], "mask": [[600, 560], [600, 700], [640, 700], [640, 560]],
                 "label": "walk to the door", "kind": "walk"}]

    monkeypatch.setattr(gemini, "segment_yard", fake_segment)
    for _ in range(2):
        got = body_of(guest_call("POST /api/photos/{id}/area", {}, cookies=cookies, path={"id": photo_id}))
        assert [a["label"] for a in got["areas"]] == ["lawn"]          # walks never reach the paint tool
    assert len(asked) == 1
    photo = table().get_item(Key={"pk": f"PHOTO#{photo_id}"})["Item"]
    assert photo["area_v"] == 4 and [w["label"] for w in area.walks(photo["area"])] == ["walk to the door"]
