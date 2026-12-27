"""Worker tests with the AI calls replaced by fakes (moto has no Bedrock)."""
import io
import json

import boto3
import pytest
from botocore.exceptions import ClientError
from conftest import BUCKET, PREFS, REGION, make_jpeg
from PIL import Image

import ai
import gemini
import worker
from options import validate_prefs

DESIGN_ID = "a" * 32
PLAN = {
    "is_yard": True, "design_summary": "Replace the lawn with blooms.",
    "zones": [{"where": "strip between the driveway and the front walk", "design": "3 lavender, 5 salvia in bark mulch"},
              {"where": "bed under the front window", "design": "low catmint border with steel edging"}],
    "preserve": ["white SUV in the garage"],
    "plants": [{"name": "Salvia 'Hot Lips'", "why": "Long bloom", "water": "low"},
               {"name": "Oleander", "why": "Tough", "water": "low"}],
    "materials": ["flagstone path"], "phasing": "", "care": "Prune twice a year.",
    "visual_details": "flagstone path curving to the oak",
    "screening_plants": ["large shrub in front of the porch window"],
    "focal_point": "a multi-trunk redbud in the middle of the main bed",
}
RENDER_COLORS = [(200, 40, 40), (40, 40, 200)]  # render 1 red, render 2 blue


def fake_png(n, size=(1184, 888)):
    """Gemini answers at its own size and shape, not the photo's."""
    buffer = io.BytesIO()
    Image.new("RGB", size, RENDER_COLORS[(n - 1) % 2]).save(buffer, "PNG")
    return buffer.getvalue()


def centre_colour(data):
    image = Image.open(io.BytesIO(data)).convert("RGB")
    return image.getpixel((image.width // 2, image.height // 2)), image.size


GOOD_REVIEW = {"house_preserved": True, "kept_items_present": True, "realistic": True, "style_match": 4, "issues": ""}


@pytest.fixture
def design(aws, monkeypatch):
    s3 = boto3.client("s3", region_name=REGION)
    s3.put_object(Bucket=BUCKET, Key="clean/p.jpg", Body=make_jpeg(1024, 768, gps=False))
    table = boto3.resource("dynamodb", region_name=REGION).Table("yardviz")
    prefs = validate_prefs(PREFS, ["Large oak tree"])
    table.put_item(Item={"pk": f"DESIGN#{DESIGN_ID}", "owner": "u", "status": "queued", "photo_id": "p",
                         "clean_key": "clean/p.jpg", "prefs": prefs, "photo_summary": "A front lawn.",
                         "created_at": 1})
    calls = {"renders": [], "reviews": [], "plan": None, "review_answers": [dict(GOOD_REVIEW)]}

    def fake_ask(images, system, question, **kw):
        if system == worker.PLAN_SYSTEM:
            calls["plan"] = question
            return dict(PLAN)
        calls["reviews"].append(question)
        answers = calls["review_answers"]
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def fake_gemini(photo, instruction, extra_images=()):
        calls["renders"].append({"instruction": instruction, "extra": list(extra_images)})
        if calls.get("gemini_error"):
            raise calls["gemini_error"]
        return fake_png(len(calls["renders"])), "image/png"

    monkeypatch.setattr(ai, "ask_json", fake_ask)
    monkeypatch.setattr(gemini, "edit_image", fake_gemini)
    return {"table": table, "s3": s3, "calls": calls}


def run(attempt=1):
    return worker.handler({"Records": [{"messageId": "m1", "body": json.dumps({"id": DESIGN_ID}),
                                        "attributes": {"ApproximateReceiveCount": str(attempt)}}]}, None)


def item(design):
    return design["table"].get_item(Key={"pk": f"DESIGN#{DESIGN_ID}"})["Item"]


def test_pet_toxic_plants_are_removed_when_asked(design):
    run()
    names = [p["name"] for p in item(design)["analysis"]["plants"]]
    assert names == ["Salvia 'Hot Lips'"]


def test_gemini_error_fails_the_design_and_logs_for_the_alarm(design, capsys):
    design["calls"]["gemini_error"] = gemini.GeminiError("HTTP 403: API key not valid")
    assert run() == {"batchItemFailures": []}
    d = item(design)
    assert d["status"] == "failed" and "having trouble" in d["message"]
    assert '"event": "gemini_error"' in capsys.readouterr().out


def test_never_more_than_three_renders_and_keeps_the_better_one(design):
    design["calls"]["review_answers"] = [
        {**GOOD_REVIEW, "style_match": 2, "issues": "style weak"},
        {**GOOD_REVIEW, "house_preserved": False, "issues": "house changed"},
        {**GOOD_REVIEW, "garage_preserved": False, "issues": "garage changed"},
    ]
    run()
    d = item(design)
    assert len(design["calls"]["renders"]) == 3
    assert d["quality"]["passed"] is False
    assert d["quality"]["note"] == "The style didn't come through as strongly as we'd like."
    assert d["quality"]["issues"] == "style weak"
    colour, _ = centre_colour(design["s3"].get_object(Bucket=BUCKET, Key=d["design_key"])["Body"].read())
    assert colour[0] > 150 and colour[2] < 90  # the first (red) render was kept


def test_throttling_retries_once_then_fails(design, monkeypatch):
    def throttled(*a, **k):
        raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "Converse")
    monkeypatch.setattr(gemini, "edit_image", throttled)
    assert run() == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert run(attempt=2) == {"batchItemFailures": []}
    assert item(design)["status"] == "failed"


def test_bad_model_output_fails_cleanly(design, monkeypatch):
    def broken(*a, **k):
        raise ValueError("model returned no JSON")
    monkeypatch.setattr(ai, "ask_json", broken)
    assert run() == {"batchItemFailures": []}
    assert item(design)["status"] == "failed"


def test_already_finished_design_is_skipped(design):
    run()
    design["calls"]["renders"].clear()
    run()
    assert design["calls"]["renders"] == []


def test_parse_json_handles_extra_text():
    assert ai.parse_json('Here you go:\n{"is_yard": true}\nThanks') == {"is_yard": True}


# ---------- Gemini (default method in production) ----------

def test_gemini_follows_the_designers_brief_and_uses_preferences(design, monkeypatch):
    run()
    d = item(design)
    assert d["status"] == "done" and d["quality"]["method"] == "gemini"
    brief = design["calls"]["renders"][0]["instruction"]
    assert "KEEP EXACTLY THE SAME" in brief and "an open garage and what is in it" in brief
    assert "white SUV in the garage" in brief and "the large oak tree" in brief  # plan + homeowner keep items
    assert "strip between the driveway and the front walk: 3 lavender, 5 salvia" in brief
    assert d["design_key"] == f"designs/{DESIGN_ID}.jpg"
    obj = design["s3"].get_object(Bucket=BUCKET, Key=d["design_key"])
    assert obj["ContentType"] == "image/jpeg"
    assert d["analysis"]["zones"][0]["where"].startswith("strip between")
    assert "Pollinator cottage style" in brief and "purple" in brief and "Keep healthy trees" in brief  # style, colors, change
    assert "Budget: $5,000-$15,000" in design["calls"]["plan"] and "We love lavender" in design["calls"]["plan"]
    assert d["quality"]["passed"] is True and d["quality"]["renders"] == 1


def test_gemini_retry_uses_a_firmer_instruction(design, monkeypatch):
    design["calls"]["review_answers"] = [
        {**GOOD_REVIEW, "house_preserved": False, "issues": "garage door changed"}, dict(GOOD_REVIEW)]
    run()
    second = design["calls"]["renders"][1]["instruction"]
    assert "IMPORTANT" in second and "garage door changed" in second
    assert item(design)["quality"]["settings"] == "gemini (firmer)"


def test_gemini_rate_limit_retries_the_message(design, monkeypatch):
    design["calls"]["gemini_error"] = gemini.GeminiTransient("HTTP 429")
    assert run() == {"batchItemFailures": [{"itemIdentifier": "m1"}]}


def test_gemini_safety_block_is_a_friendly_rejection(design, monkeypatch):
    design["calls"]["gemini_error"] = gemini.GeminiBlocked("IMAGE_SAFETY")
    run()
    assert item(design)["status"] == "rejected"


def test_extract_image_from_gemini_response():
    import base64
    ok = {"candidates": [{"content": {"parts": [{"text": "here"},
          {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"img").decode()}}]}}]}
    assert gemini.extract_image(ok) == (b"img", "image/png")
    with pytest.raises(gemini.GeminiBlocked):
        gemini.extract_image({"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(gemini.GeminiBlocked):
        gemini.extract_image({"candidates": [{"finishReason": "IMAGE_SAFETY", "content": {"parts": []}}]})
    with pytest.raises(gemini.GeminiError):
        gemini.extract_image({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "no"}]}}]})


def test_gemini_key_is_read_from_ssm_and_cached(aws, monkeypatch):
    import boto3 as b3
    b3.client("ssm", region_name=REGION).put_parameter(
        Name="/yardviz/gemini-api-key", Value="test-key", Type="SecureString")
    gemini._key.update(value=None, loaded=0)
    assert gemini.api_key() == "test-key"


def test_gemini_request_format(monkeypatch):
    """The exact HTTP call: URL, key header, image + instruction, image-only output."""
    import base64
    import io as _io
    import json as _json
    sent = {}

    class FakeResponse(_io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout):
        sent["url"], sent["headers"], sent["body"] = request.full_url, dict(request.headers), _json.loads(request.data)
        reply = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png",
                                                                       "data": base64.b64encode(b"out").decode()}}]}}]}
        return FakeResponse(_json.dumps(reply).encode())

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(gemini, "api_key", lambda: "k123")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-nano-banana-3")
    assert gemini.edit_image(b"jpegbytes", "do it") == (b"out", "image/png")
    assert sent["url"] == "https://generativelanguage.googleapis.com/v1/models/gemini-nano-banana-3:generateContent"
    assert sent["headers"]["X-goog-api-key"] == "k123"
    parts = sent["body"]["contents"][0]["parts"]
    assert parts[0]["inline_data"]["mime_type"] == "image/jpeg" and parts[1]["text"] == "do it"
    assert sent["body"]["generationConfig"]["responseModalities"] == ["IMAGE"]


# ---------- before and after line up (align.py) ----------

def test_before_and_after_are_saved_at_exactly_the_same_size(design):
    run()
    d = item(design)
    before = design["s3"].get_object(Bucket=BUCKET, Key=d["before_key"])["Body"].read()
    after = design["s3"].get_object(Bucket=BUCKET, Key=d["design_key"])["Body"].read()
    _, before_size = centre_colour(before)
    _, after_size = centre_colour(after)
    assert before_size == after_size == (1024, 768)  # Gemini's 1184x888 was fitted to the photo
    assert [int(n) for n in d["image_size"]] == [1024, 768]
    assert d["before_key"] == f"designs/{DESIGN_ID}-before.jpg"


def test_unreadable_gemini_image_fails_and_alerts(design, monkeypatch, capsys):
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (b"not an image", "image/png"))
    run()
    assert item(design)["status"] == "failed"
    assert '"event": "gemini_error"' in capsys.readouterr().out


# ---------- keep checklist, hidden areas, stricter review (ADR-0011) ----------

def test_brief_always_has_the_full_keep_checklist_and_the_hidden_plants(design):
    run()
    brief = design["calls"]["renders"][0]["instruction"]
    # This plan names only the car: the standard list fills in the rest.
    for words in ("roof, walls, windows, front door", "every existing tree", "No crop and no zoom", "the full width of the public sidewalk",
                  "Nothing grows, sits or spills onto the driveway"):
        assert words in brief, words
    assert "at full height, so nothing behind them is invented: large shrub in front of the porch window" in brief
    assert "about three years after planting" in brief


def test_plan_asks_for_a_designed_garden_with_local_plants(design):
    run()
    plan_question = design["calls"]["plan"]
    assert "screening_plants" in plan_question and "focal_point" in plan_question
    assert "Mexican bush sage" in plan_question  # the pollinator palette
    assert "Home Depot" in plan_question and "invasive" in plan_question
    assert "Plants that hide part of the house in the original: large shrub" in design["calls"]["reviews"][0]


def test_revealing_hidden_parts_of_the_house_fails_and_the_retry_keeps_the_plants(design):
    design["calls"]["review_answers"] = [
        {**GOOD_REVIEW, "hidden_revealed": True, "issues": "porch shrub removed"}, dict(GOOD_REVIEW)]
    run()
    second = design["calls"]["renders"][1]["instruction"]
    assert "Put these back exactly as they are in the second image" in second and "porch shrub removed" in second
    assert len(design["calls"]["renders"][1]["extra"]) == 1      # the photo goes along, to put it back from
    assert item(design)["quality"]["passed"] is True and item(design)["quality"]["renders"] == 2


def test_changed_paving_fails_with_a_clear_note(design):
    bad = {**GOOD_REVIEW, "paving_preserved": False, "issues": "lavender over the sidewalk"}
    design["calls"]["review_answers"] = [bad, bad]
    run()
    q = item(design)["quality"]
    assert q["passed"] is False and "Some of the paving" in q["note"]
    assert "Plants or beds cover paving" in design["calls"]["renders"][1]["instruction"]


def test_older_reviews_without_the_new_keys_still_pass():
    assert worker.passed(dict(GOOD_REVIEW))
    assert not worker.passed({**GOOD_REVIEW, "outside_preserved": False})


def test_every_style_has_a_palette_and_a_focal_point():
    from options import STYLES
    for key, style in STYLES.items():
        assert style["palette"] and style["focal"], key
    assert "lantana" not in STYLES["family_lawn_lite"]["palette"].lower()  # toxic to pets



def test_a_covered_garage_fails_the_review_and_retries_with_a_garage_warning():
    good = {"house_preserved": True, "garage_preserved": True, "hidden_revealed": False, "realistic": True,
            "style_match": 4}
    covered = {**good, "garage_preserved": False, "issues": "planter built across the open garage"}
    assert worker.passed(good) and not worker.passed(covered)
    assert worker.score(good) > worker.score(covered)
    assert "garage" in worker.friendly_note(covered)
    emphasis = worker.retry_emphasis(covered, {"labels": {"style": "Modern low-maintenance"}})
    assert "garage" in emphasis and "Plant nothing in front of the garage" in emphasis
    # Reviews from before the garage key existed still pass.
    assert worker.passed({k: v for k, v in good.items() if k != "garage_preserved"})


def test_photo_check_warns_about_an_open_garage():
    import photo_check
    result = photo_check.decide({"is_yard": True, "yard_fraction": 0.6, "garage_open": True, "lighting": "good",
                                 "framing": "good", "obstruction": ""})
    assert result["verdict"] == "warn" and "garage door is open" in result["warnings"][0]
