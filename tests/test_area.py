"""v17 (ADR-0018): mark the area to redesign."""
import base64
import io
import json

import boto3
import pytest
from conftest import BUCKET, PREFS, REGION, make_jpeg
from PIL import Image
from test_api import sent  # noqa: F401  (fixture)
from test_guests import body_of, guest_call, guest_design
from test_worker import DESIGN_ID, design, item, run  # noqa: F401  (fixtures)

import area
import gemini
from common import table


def mask_data_url(width=400, height=300, box=(0, 150, 400, 300), alpha=True):
    """A browser-style mask: painted pixels opaque, the rest transparent."""
    image = Image.new("RGBA" if alpha else "L", (width, height), (0, 0, 0, 0) if alpha else 0)
    image.paste((255, 255, 255, 255) if alpha else 255, box)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


# ---------- the module ----------

def test_decode_mask_reads_alpha_or_brightness():
    mask, png, covered = area.decode_mask(mask_data_url())
    assert mask.mode == "L" and abs(covered - 0.5) < 0.01 and png[:8] == b"\x89PNG\r\n\x1a\n"
    assert abs(area.decode_mask(mask_data_url(alpha=False))[2] - 0.5) < 0.01
    for bad in ("", "not base64!", base64.b64encode(b"GIF89a....").decode(), mask_data_url(10, 10, (0, 0, 10, 10))):
        with pytest.raises(area.BadMask):
            area.decode_mask(bad)


def test_polygons_are_read_in_whichever_order_matches_their_box():
    # The curb strip from Gemini 3.8 Flash: box_2d is [ymin, xmin, ymax, xmax]; points come as [y, x].
    box = [730, 445, 860, 1000]
    yx = {"box_2d": box, "label": "strip", "mask": [[735, 450], [730, 1000], [860, 1000], [858, 600], [850, 445]]}
    xy = {"box_2d": box, "label": "strip", "mask": [[450, 735], [1000, 730], [1000, 860], [600, 858], [445, 850]]}
    inbox = {"box_2d": box, "label": "strip", "mask": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]}
    box_only = {"box_2d": [0, 0, 100, 100], "label": "gravel"}
    out = area.clean_polygons([yx, xy, inbox, box_only, "junk", {"mask": [[1, 2]]}])
    assert [a["label"] for a in out] == ["strip", "strip", "strip", "gravel"]
    assert out[0]["points"][0] == [450, 735] and out[1]["points"] == out[0]["points"]
    assert out[2]["points"] == [[445, 730], [1000, 730], [1000, 860], [445, 860]]
    assert out[3]["points"] == [[0, 0], [100, 0], [100, 100], [0, 100]]
    assert all(isinstance(v, int) for a in out for p in a["points"] for v in p)
    # Covered share matches the box, not a sliver.
    mask = area.from_polygons([out[0]["points"]], 1000, 1000)
    assert area.coverage(mask) > 0.05


def test_composite_keeps_the_photo_outside_the_marked_area():
    base = Image.new("RGB", (400, 300), (120, 120, 120))
    design_img = Image.new("RGB", (400, 300), (20, 200, 20))
    buffer = io.BytesIO()
    design_img.save(buffer, "JPEG")
    mask = Image.new("L", (400, 300), 0)
    mask.paste(255, (0, 200, 400, 300))
    out = Image.open(io.BytesIO(area.composite(base, buffer.getvalue(), mask))).convert("RGB")
    top = out.getpixel((200, 40))      # the "house": far above the area
    inside = out.getpixel((200, 280))  # inside the marked area
    assert abs(top[1] - 120) < 8 and inside[1] > 180
    assert out.getpixel((200, 190))[1] > 150  # plants may rise a little above the bed


# ---------- API ----------

def test_design_with_a_marked_area_and_its_variant(sent):  # noqa: F811
    cookies, first = guest_design(mask=mask_data_url())
    assert first["statusCode"] == 200, first["body"]
    design_id = body_of(first)["id"]
    stored = table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]
    assert stored["mask_key"].startswith("clean/masks/") and float(stored["mask_coverage"]) == pytest.approx(0.5, abs=0.01)
    s3 = boto3.client("s3", region_name=REGION)
    view = Image.open(io.BytesIO(s3.get_object(Bucket=BUCKET, Key=stored["mask_view_key"])["Body"].read()))
    assert view.mode == "RGBA"
    got = body_of(guest_call("GET /api/designs/{id}", cookies=cookies, path={"id": design_id}))
    assert got["mask_url"]


def test_marking_almost_nothing_is_refused(sent):  # noqa: F811
    _, response = guest_design(mask=mask_data_url(box=(0, 0, 2, 2)))
    assert response["statusCode"] == 400 and "mark at least one area" in body_of(response)["error"]
    _, response = guest_design(ip="198.51.100.77", mask="data:image/png;base64,AAAA")
    assert response["statusCode"] == 400 and "couldn't read the area" in body_of(response)["error"]


def test_area_suggestion_is_saved_and_falls_back_politely(sent, monkeypatch):  # noqa: F811
    upload = guest_call("POST /api/uploads", {"agree": True})
    cookies = [upload["cookies"][0].split(";")[0]]
    key = body_of(upload)["key"]
    boto3.client("s3", region_name=REGION).put_object(Bucket=BUCKET, Key=key, Body=make_jpeg(), ContentType="image/jpeg")
    photo_id = body_of(guest_call("POST /api/photos/check", {"key": key}, cookies=cookies))["photoId"]
    asked = []

    def fake_segment(photo, timeout=22):
        asked.append(Image.open(io.BytesIO(photo)).size)
        return [{"box_2d": [600, 0, 1000, 1000], "mask": [[0, 600], [1000, 600], [1000, 1000], [0, 1000]], "label": "lawn"}]

    monkeypatch.setattr(gemini, "segment_yard", fake_segment)
    first = body_of(guest_call("POST /api/photos/{id}/area", {}, cookies=cookies, path={"id": photo_id}))
    again = body_of(guest_call("POST /api/photos/{id}/area", {}, cookies=cookies, path={"id": photo_id}))
    assert first["areas"][0]["label"] == "lawn" and again == first and len(asked) == 1
    assert max(asked[0]) <= 1024

    table().update_item(Key={"pk": f"PHOTO#{photo_id}"}, UpdateExpression="REMOVE area")
    monkeypatch.setattr(gemini, "segment_yard", lambda photo, timeout=22: (_ for _ in ()).throw(gemini.GeminiError("404")))
    failed = body_of(guest_call("POST /api/photos/{id}/area", {}, cookies=cookies, path={"id": photo_id}))
    assert failed["areas"] == [] and "paint the areas" in failed["message"]
    # Someone else's photo is not found.
    assert guest_call("POST /api/photos/{id}/area", {"agree": True}, path={"id": photo_id})["statusCode"] in (400, 401)


def test_sample_yard_comes_with_its_area(sent):  # noqa: F811
    s3 = boto3.client("s3", region_name=REGION)
    s3.put_object(Bucket=BUCKET, Key="samples/sample-yard.jpg", Body=make_jpeg(gps=False))
    check = json.loads(open("samples/sample-yard.json").read())
    s3.put_object(Bucket=BUCKET, Key="samples/sample-yard.json", Body=json.dumps(check).encode())
    started = guest_call("POST /api/sample", {"agree": True})
    cookies = [started["cookies"][0].split(";")[0]]
    photo_id = body_of(started)["photoId"]
    areas = body_of(guest_call("POST /api/photos/{id}/area", {}, cookies=cookies, path={"id": photo_id}))["areas"]
    assert [a["label"] for a in areas] == ["Beds by the porch", "Strip by the curb"]


# ---------- worker ----------

def test_worker_shows_gemini_the_area_and_keeps_the_rest(design):  # noqa: F811
    s3 = design["s3"]
    mask = Image.new("L", (1024, 768), 0)
    mask.paste(255, (0, 576, 1024, 768))  # the bottom quarter
    s3.put_object(Bucket=BUCKET, Key="clean/masks/p-1.png", Body=area.to_png(mask))
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET mask_key = :k",
                                ExpressionAttributeValues={":k": "clean/masks/p-1.png"})
    run()
    done = item(design)
    assert done["status"] == "done" and done["quality"]["marked"] is True
    render = design["calls"]["renders"][0]
    assert len(render["extra"]) == 1 and "SECOND image" in render["instruction"]
    before = Image.open(io.BytesIO(s3.get_object(Bucket=BUCKET, Key=done["before_key"])["Body"].read())).convert("RGB")
    after = Image.open(io.BytesIO(s3.get_object(Bucket=BUCKET, Key=done["design_key"])["Body"].read())).convert("RGB")
    top_before, top_after = before.getpixel((512, 100)), after.getpixel((512, 100))
    assert all(abs(a - b) < 12 for a, b in zip(top_before, top_after))   # the "house" is the photo
    assert after.getpixel((512, 740))[0] > 150                           # the red render inside the area


def test_designs_without_an_area_work_as_before(design):  # noqa: F811
    run()
    assert item(design)["quality"]["marked"] is False
    assert design["calls"]["renders"][0]["extra"] == []


def test_segment_yard_parses_the_json_answer(monkeypatch):
    sent_body = {}

    class Reply:
        def __init__(self, data):
            self.data = data

        def read(self):
            return self.data

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout):
        sent_body.update(json.loads(request.data), url=request.full_url)
        text = 'Here: [{"box_2d": [1, 2, 3, 4], "mask": [[1, 1], [2, 2], [3, 1]], "label": "lawn"}]'
        return Reply(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(gemini, "api_key", lambda: "k")
    monkeypatch.setenv("SEGMENT_MODEL", "gemini-test-flash")
    assert gemini.segment_yard(b"jpeg")[0]["label"] == "lawn"
    assert sent_body["url"].endswith("/v1beta/models/gemini-test-flash:generateContent")
    assert sent_body["generationConfig"]["responseMimeType"] == "application/json"
    schema = sent_body["generationConfig"]["responseSchema"]
    assert schema["items"]["properties"]["mask"]["items"]["items"]["type"] == "INTEGER"


def test_segment_yard_steps_down_thinking_levels_the_model_refuses(monkeypatch):
    levels = []

    def fake_post(model, body, timeout, api=None):
        level = (body["generationConfig"].get("thinkingConfig") or {}).get("thinkingLevel")
        levels.append(level)
        if level == "low":
            raise gemini.GeminiError('HTTP 400: "Thinking level LOW is not supported for this model."')
        return {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}

    monkeypatch.setattr(gemini, "_post", fake_post)
    monkeypatch.setattr(gemini, "_thinking", {"level": None})
    assert gemini.segment_yard(b"jpeg") == []
    assert levels == ["low", "minimal"]
    gemini.segment_yard(b"jpeg")
    assert levels == ["low", "minimal", "minimal"]  # remembered
