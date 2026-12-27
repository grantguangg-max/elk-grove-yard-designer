"""v25 (ADR-0031) and v26 (ADR-0032): the plan stops asking for objects the review rejects, the picture is
shown as drawn, the code's own measurements replace the reviewer's guesses, and the second render fixes
the first."""
import io
import json
import os
from pathlib import Path
from unittest import mock

import pytest
from conftest import BUCKET
from PIL import Image, ImageDraw
from test_paving import H, W, _noise, close, jpeg, pixel, scene
from test_worker import DESIGN_ID, design, item, run  # noqa: F401

import align
import area
import compose
import gemini
import options
import photo_check
import worker

FIT = {"scale": 1.0, "dx": 0.0, "dy": 0.0}
GOOD = {"house_preserved": True, "garage_preserved": True, "hidden_revealed": False, "realistic": True,
        "style_match": 4, "entry_clear": True, "paving_preserved": True, "outside_preserved": True,
        "kept_items_present": True, "added_objects": False}


def prefs(**kw):
    return {"features": [], "notes": "", "keep": [], "area": "front",
            "labels": {"style": "Pollinator cottage", "area": "Front yard", "features": []}, **kw}


def box(x0, y0, x1, y1):
    """A rectangle in photo pixels as an outline in 0-1000."""
    return [[x / W * 1000, y / H * 1000] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


YARD = [box(0, 302, 498, 398), box(0, 432, W, 468)]


# ---------- the plan doesn't ask for what the review rejects ----------

@pytest.mark.parametrize("style", list(options.STYLES))
def test_no_style_suggests_an_object_the_review_rejects(style):
    for key in ("focal", "prompt", "palette"):
        assert not options.mentions_unasked(options.STYLES[style][key], prefs()), (style, key)


def test_a_plan_loses_objects_nobody_asked_for():
    plan = worker.clean_plan({
        "zones": [{"where": "front walk", "design": "Simple black metal garden arbor (3-4 ft tall) with star jasmine."},
                  {"where": "left bed", "design": "7 lavender in a drift. A stone birdbath in the middle; 3 roses behind."}],
        "focal_point": "A low concrete bench by the walk.", "design_summary": "A cottage garden with an arbor.",
        "materials": ["Bark mulch", "Low-voltage path lights"]}, prefs())
    assert [z["design"] for z in plan["zones"]] == ["7 lavender in a drift. 3 roses behind."]
    assert plan["focal_point"] == "" and plan["materials"] == ["Bark mulch"]
    assert plan["design_summary"] == "A pollinator cottage garden for this front yard."


def test_objects_the_homeowner_asked_for_stay():
    text = "A stone birdbath among the roses."
    assert not options.mentions_unasked(text, prefs(notes="we'd love a birdbath by the roses"))
    assert options.mentions_unasked(text, prefs(notes="please, no birdbath"))
    assert not options.mentions_unasked("Two benches by the fire pit", prefs(notes="room for a bench"))
    assert not options.mentions_unasked("A seat wall", prefs(features=["patio_seating"]))
    assert not options.mentions_unasked("Path lights along the walk", prefs(features=["lighting"]))
    # Everyday planting words aren't objects.
    for fine in ("Arbutus unedo", "arching deer grass", "5-gallon pots", "a boulder group", "light green leaves"):
        assert not options.mentions_unasked(fine, prefs()), fine


def test_the_planner_is_told_which_yard_areas_exist():
    assert "front lawn; strip by the curb" in worker.yard_block({"labels": ["front lawn", "strip by the curb"]})
    assert "no curb strip unless it is listed" in worker.yard_block({"labels": ["front lawn"]})
    assert worker.yard_block(None) == ""


# ---------- a picture with things wrong in it ----------

def drawn(base):
    """What Gemini sends back: new planting, but also a different sky, a repainted garage door,
    plants over half the sidewalk and a tree that grows out of the lawn in front of the house."""
    out = base.copy()
    d = ImageDraw.Draw(out)
    d.rectangle((0, 0, W, 60), fill=(170, 205, 245))                 # sky
    d.rectangle((470, 210, 560, 260), fill=(120, 90, 70))            # garage door
    _noise(d, (0, 302, 498, 414), (110, 70, 130), 30, 9)             # planting over lawn and sidewalk
    d.rectangle((200, 200, 214, 330), fill=(90, 60, 40))             # new tree: trunk
    d.ellipse((150, 130, 264, 220), fill=(230, 120, 160))            # and canopy
    _noise(d, (0, 432, W, 468), (110, 70, 130), 30, 7)
    return out


# ---------- v25.2: what the first test set showed ----------

def hazy(img):
    """The blue cast of a real phone photo."""
    return img.point([min(255, max(0, round(v * g + o))) for g, o in ((0.72, -14), (0.86, 6), (0.9, 40)) for v in range(256)])


def test_colours_that_already_agree_are_left_alone():
    base = scene()
    picture = jpeg(drawn(base))
    assert compose.match_colour(base, picture, YARD) == picture


def test_paving_is_found_in_a_photo_with_a_blue_cast():
    import paving
    photo = hazy(scene())
    mask, _ = paving.paving_mask(photo)
    assert mask.getpixel((300 // 4, 415 // 4)) and mask.getpixel((560 // 4, 350 // 4))   # sidewalk, driveway
    assert not mask.getpixel((300 // 4, 350 // 4))                                       # lawn


def test_a_strip_that_is_not_there_is_not_planted():
    zones = [{"where": "Strip between the sidewalk and the curb (parkway strip)", "design": "7 Lomandra in a staggered line."},
             {"where": "Lawn strip between the driveway and the sidewalk", "design": "A drift of 9 Gaillardia in mulch."}]
    without = {"labels": ["lawn by the sidewalk", "lawn on right side of driveway"]}
    plan = worker.clean_plan({"zones": [dict(z) for z in zones], "design_summary": "x"}, prefs(), without)
    assert [z["where"] for z in plan["zones"]] == [zones[1]["where"]]
    for labels in (["front lawn", "curbside strip of lawn"], ["lawn strip along curb"], []):
        assert len(worker.clean_plan({"zones": [dict(z) for z in zones]}, prefs(), {"labels": labels})["zones"]) == 2


def test_the_brief_says_when_there_is_no_curb_strip():
    from test_v244 import PREFS as FULL
    plan = {"zones": [{"where": "lawn", "design": "native drifts"}]}
    assert "This street has no planting strip" in worker.gemini_instruction({**FULL, "curb_strip": False}, plan)
    assert "This street has no planting strip" not in worker.gemini_instruction(FULL, plan)


def test_a_moved_scene_is_shown_as_drawn_without_a_strip_of_the_photo():
    import align
    base = scene()
    picture = jpeg(drawn(base).crop((0, 0, W, H - 30)).resize((W, H)))
    plain, info = align.match_to(base, picture, shift=False)
    assert info["dy"] == 0 and info["scale"] == 1.0
    assert close(pixel(plain, (300, H - 3)), pixel(picture, (300, H - 3)))


def test_yard_size_comes_from_measurements():
    assert photo_check.measured_size({"yard_width_ft": 30, "yard_depth_ft": 20, "yard_share": 0.8, "strip_sqft": 120}) == (510, 690)
    assert photo_check.measured_size({"sqft_low": 700, "sqft_high": 900}) == (700, 900)
    assert "500 to 1,500" not in photo_check.QUESTION


def test_failed_checks_are_named():
    assert worker.failed_checks(GOOD) == [] and worker.failed_checks(None) == []
    assert worker.failed_checks({**GOOD, "scene_moved": True, "realistic": False}) == ["scene_moved", "realistic"]


# ---------- v25.3: measuring, names and strips ----------

FARM = [  # a bare lot: left of the drive, between drive and walk, right of the walk, the curb strip
    [[283, 532], [240, 532], [143, 533], [73, 546], [0, 673], [91, 673], [285, 535]],
    [[526, 549], [456, 548], [424, 676], [532, 676]],
    [[571, 551], [747, 548], [866, 551], [924, 568], [994, 584], [999, 680], [608, 678]],
    [[342, 710], [680, 709], [999, 711], [999, 764], [321, 760]]]
GARAGE = {"kind": "garage_door", "label": "garage door", "points": [[293, 429], [454, 429], [454, 533], [293, 533]]}


def yards(*polygons):
    return [{"kind": "area", "label": "yard", "points": p} for p in polygons]


def test_the_yard_is_measured_from_the_garage_door():
    """A bare lot of about 1,300 sq ft that the model called 240."""
    size = area.ground_sqft(yards(*FARM) + [GARAGE], 1448, 1086)
    assert 1100 <= size <= 1600
    assert area.sqft_range(yards(*FARM) + [GARAGE], 1448, 1086) == (round(size * 0.75, -1), round(size * 1.25, -1))
    # The same photo at another size measures the same.
    assert abs(area.ground_sqft(yards(*FARM) + [GARAGE], 724, 543) - size) < 0.1 * size


def test_no_door_or_a_strange_one_measures_nothing():
    assert area.ground_sqft(yards(*FARM), 1448, 1086) is None
    assert area.ground_sqft([GARAGE], 1448, 1086) is None
    high = {**GARAGE, "points": [[293, 20], [454, 20], [454, 120], [293, 120]]}
    assert area.ground_sqft(yards(*FARM) + [high], 1448, 1086) is None


def test_doors_are_rulers_and_nothing_else():
    out = area.clean_polygons([
        {"kind": "area", "label": "front lawn", "box_2d": [600, 0, 700, 900], "mask": [[0, 600], [900, 600], [900, 700], [0, 700]]},
        {"kind": "garage_door", "label": "garage door", "box_2d": [430, 290, 530, 450], "mask": []}])
    areas, plants = area.split(out)
    assert [a["label"] for a in areas] == ["front lawn"] and plants == [] and area.walks(out) == []
    assert [o["points"] for o in out if o["kind"] == "garage_door"] == [[[290, 430], [450, 430], [450, 530], [290, 530]]]


def test_things_with_the_same_name_are_told_apart():
    shrub = {"kind": "plant", "label": "large shrub"}
    out = area.clean_polygons([{**shrub, "mask": [[x, 400], [x + 50, 400], [x + 50, 500]]} for x in (700, 100, 400)])
    assert [o["label"] for o in out] == ["large shrub (right)", "large shrub (left)", "large shrub (middle)"]
    assert "lawn by the sidewalk" not in gemini.SEGMENT_PROMPT        # example names were copied word for word


def test_a_curb_strip_is_seen_from_its_place_not_its_name():
    assert area.has_strip_below(FARM) and not area.has_strip_below(FARM[:3])
    assert worker.has_curb_strip(worker.yard_from(yards(*FARM))) is True
    assert worker.has_curb_strip(worker.yard_from(yards(*FARM[:3]))) is False


def test_an_outline_that_stops_short_of_the_photos_side_runs_to_it():
    assert area.to_frame([[8, 600], [500, 600], [986, 700]]) == [[0, 600], [500, 600], [1000, 700]]


def test_a_side_yard_keeps_its_beds_where_they_are():
    assert "Raised beds" in options.SIDE_RULE and "don't add, move or mirror" in options.SIDE_RULE


def test_a_moved_scene_fails_and_starts_over():
    r = worker.measured(GOOD, {"moved": True}, [])
    assert not worker.passed(r) and not worker.can_touch_up(r) and worker.score(r) < worker.score(GOOD)
    assert "line up" in worker.friendly_note(r)
    assert "exactly the same position and size" in worker.retry_emphasis(r, prefs())


def test_which_problems_are_touched_up():
    assert worker.can_touch_up({**GOOD, "added_objects": True})
    assert worker.can_touch_up({**GOOD, "entry_clear": False, "kept_items_present": False})
    assert not worker.can_touch_up(GOOD) and not worker.can_touch_up(None)
    # v26: the photo goes along, so plants that hid part of the house can be put back too
    assert worker.can_touch_up({**GOOD, "hidden_revealed": True}) and worker.can_touch_up({**GOOD, "paving_preserved": False})
    for bad in ({"house_preserved": False}, {"style_match": 2}, {"realistic": False}, {"scene_moved": True}):
        assert not worker.can_touch_up({**GOOD, "added_objects": True, **bad})
    text = worker.touch_up_instruction({**GOOD, "added_objects": True, "issues": "metal arch over the walk"}, prefs())
    assert "metal arch over the walk" in text and "Remove every object" in text


def test_the_second_render_starts_from_the_first_picture(design, monkeypatch):  # noqa: F811
    sent = []
    first = gemini.edit_image

    def edit(photo, instruction, **kw):
        sent.append((photo, instruction))
        return first(photo, instruction, **kw)
    monkeypatch.setattr(gemini, "edit_image", edit)
    answers = [{**GOOD, "added_objects": True, "issues": "a metal arbor"}, GOOD]
    monkeypatch.setattr(worker, "review", lambda *a, **k: answers.pop(0))
    run()
    done = item(design)
    assert done["status"] == "done" and done["quality"]["passed"] and int(done["quality"]["renders"]) == 2
    assert sent[1][0] != sent[0][0] and "Fix only these" in sent[1][1] and "a metal arbor" in sent[1][1]
    assert done["quality"]["settings"] == "gemini (touch-up)"


def test_an_error_on_the_second_render_keeps_the_first(design, monkeypatch):  # noqa: F811
    first, calls = gemini.edit_image, []

    def edit(*a, **kw):
        calls.append(1)
        if len(calls) > 1:
            raise gemini.GeminiTransient("HTTP 503")
        return first(*a, **kw)
    monkeypatch.setattr(gemini, "edit_image", edit)
    monkeypatch.setattr(worker, "review", lambda *a, **k: {**GOOD, "house_preserved": False})
    run()
    assert item(design)["status"] == "done" and len(calls) == 2


def test_the_worker_uses_the_outlines_saved_with_the_photo(design, monkeypatch):  # noqa: F811
    base = scene()
    design["s3"].put_object(Bucket=BUCKET, Key="clean/p.jpg", Body=jpeg(base))
    saved = [{"id": "a1", "kind": "area", "label": "front lawn", "points": YARD[0]},
             {"id": "a2", "kind": "area", "label": "strip by the curb", "points": YARD[1]}]
    design["table"].put_item(Item={"pk": "PHOTO#p1", "area": json.loads(json.dumps(saved), parse_float=str)})
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET photo_id = :p",
                                ExpressionAttributeValues={":p": "p1"})
    buf = io.BytesIO()
    drawn(base).save(buf, "PNG")
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (buf.getvalue(), "image/png"))
    run()
    done = item(design)
    q = done["quality"]
    assert done["status"] == "done" and float(q["edges"]) > 0.8 and "covered" in q and "yard_only" not in q
    # v26: shown as it was drawn. The new sky and the garage door are the reviewer's to judge, not pasted over.
    out = design["s3"].get_object(Bucket=BUCKET, Key=done["design_key"])["Body"].read()
    assert close(pixel(out, (500, 230)), (120, 90, 70))


# ---------- yard size and photo shape ----------

def test_a_front_yard_is_not_estimated_as_a_field():
    assert photo_check.yard_size(2800, 3400, "front", "medium") == (1650, 2000)
    assert photo_check.yard_size(800, 1200, "front", "medium") == (800, 1200)
    assert photo_check.yard_size(2800, 3400, "front", "high") == (2800, 3400)
    assert photo_check.yard_size(2800, 3400, "back", "low") == (2800, 3400)
    assert photo_check.yard_size(0, 500, "front", "high") == (0, 0)
    assert "16 ft wide" in photo_check.QUESTION


def test_the_browser_keeps_the_photos_shape():
    js = (Path(__file__).resolve().parents[1] / "web" / "design.js").read_text()
    assert "/ 64) * 64" not in js and "canvas.width = Math.round(sw * scale);" in js


# ---------- the test set runner ----------

def test_the_test_set_runs_the_whole_engine_and_compares_runs(monkeypatch, tmp_path, capsys):
    import importlib
    import sys
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / "scripts"))
    sys.modules.pop("run_test_set", None)
    with mock.patch.dict(os.environ):           # the script sets the engine's environment when it loads
        runner = importlib.import_module("run_test_set")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "OUT", tmp_path / "out")
    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("a-home.jpg", "b-home.png"):
        scene().save(photos / name)
    asked = []
    monkeypatch.setattr(photo_check, "ask_model", lambda jpeg: asked.append(1) or {
        "is_yard": True, "area_guess": "front", "sqft_low": 800, "sqft_high": 1200, "sqft_confidence": "medium",
        "has_lawn": True, "keep_candidates": ["Driveway", "Established lawn"], "sun_guess": "full_sun"})
    outlines = [{"kind": "area", "label": "front lawn", "box_2d": None, "mask": YARD[0]}]
    # (no door in view: the size stays the photo check's)
    monkeypatch.setattr(gemini, "segment_yard", lambda *a, **k: outlines)
    plans = []
    monkeypatch.setattr(worker, "make_plan", lambda jpeg, prefs, *a, **k: plans.append(prefs) or {
        "zones": [{"where": "front lawn", "design": "A drift of 9 lavender with an arbor. Mulch throughout the bed."}]})
    buf = io.BytesIO()
    drawn(scene()).save(buf, "PNG")
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (buf.getvalue(), "image/png"))
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    for argv in (["x", str(photos), "--label", "one"], ["x", str(photos), "--label", "two", "--features", "patio_seating", "--against", "one", "--copy-to", str(tmp_path / "shared")]):
        monkeypatch.setattr(sys, "argv", argv)
        runner.main()
    saved = json.loads((tmp_path / "out" / "two" / "results.json").read_text())
    assert saved["summary"]["passed"] == 2 and saved["summary"]["errors"] == 0
    assert [r["style"] for r in saved["results"]] == list(options.STYLES)[:2]
    assert all(r["edges"] > 0.8 and "KEEP EXACTLY THE SAME" in r["brief"] for r in saved["results"])
    assert not any("arbor" in " ".join(r["zones"]) for r in saved["results"])
    assert saved["summary"]["about_usd"] < 0.12              # Nano Banana 3's price, not the last model's
    assert plans[0]["features"] == [] and plans[-1]["features"] == ["patio_seating"]
    assert plans[0]["sqft"] == 1000 and plans[0]["keep"] == ["Driveway"]
    assert len(asked) == 2                      # each photo is checked once, not again in the second run
    assert (tmp_path / "shared" / "results-two" / "raw" / "a-home-california_native-1.img").exists()
    page = (tmp_path / "out" / "two" / "report.html").read_text()
    assert "2 of 2 passed" in page and "../one/a-home-california_native.jpg" in page
    assert "report.html" in capsys.readouterr().out


# ---------- v25.4 ----------

EMPTY = {"candidates": [{"finishReason": "NO_IMAGE", "content": {"parts": []}}]}
DRAWN = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": "aW1n"}}]}}]}


def test_an_empty_answer_is_asked_again_once(monkeypatch):
    answers = [EMPTY, DRAWN]
    monkeypatch.setattr(gemini, "_post", lambda *a, **k: answers.pop(0))
    assert gemini.edit_image(b"photo", "do it") == (b"img", "image/png")
    answers[:] = [EMPTY, EMPTY, DRAWN]
    with pytest.raises(gemini.GeminiNoImage):
        gemini.edit_image(b"photo", "do it")
    assert answers == [DRAWN]


def test_no_picture_twice_tells_the_homeowner_what_to_do(design, monkeypatch, capsys):  # noqa: F811
    def nothing(*a, **k):
        raise gemini.GeminiNoImage("no image in response (finish: ['NO_IMAGE'])")
    monkeypatch.setattr(gemini, "edit_image", nothing)
    run()
    done = item(design)
    assert done["status"] == "failed" and "try again" in done["message"]
    assert '"gemini_error"' not in capsys.readouterr().out                        # no alarm email for one odd photo


def test_the_brief_keeps_boulders_off_the_driveway_and_asks_for_every_piece():
    text = worker.gemini_instruction({**prefs(), "style": "california_native", "lawn": "replace_all",
                                      "colors": "no_pref", "change": "makeover"}, {})
    assert "Boulders and shrubs sit fully inside the beds" in text
    assert "far side of the driveway" in gemini.SEGMENT_PROMPT


# ---------- v25.5 ----------

def _side_scene(planted=False, sunny=False):
    """A narrow side yard: house wall, fence, a gravel path with a bed, and a patio."""
    lift = 45 if sunny else 0
    img = Image.new("RGB", (450, 600), (150 + lift, 190, 230))
    d = ImageDraw.Draw(img)
    d.polygon([(0, 0), (130, 0), (130, 130), (40, 420), (0, 600)], fill=(170 + lift, 165 + lift, 155 + lift))
    d.rectangle((20, 40, 70, 200), fill=(40, 50, 60))
    d.polygon([(210, 120), (450, 40), (450, 420), (210, 180)], fill=(110 + lift, 80 + lift, 60))
    for x in range(220, 450, 22):
        d.line((x, 125 - (x - 210) // 3, x, 185 + (x - 210)), fill=(70, 50, 40), width=3)
    d.polygon([(130, 130), (210, 130), (430, 420), (40, 420)], fill=(150 + lift, 140 + lift, 115))
    d.polygon([(0, 420), (450, 420), (450, 600), (0, 600)], fill=(180 + lift, 178 + lift, 172 + lift))
    if planted:
        for i in range(9):
            d.ellipse((190 + i * 20, 170 + i * 24, 240 + i * 20, 215 + i * 24), fill=(110, 70 + 9 * i, 170 - 10 * i))
    return img


def _tilted(img, dy):
    out = Image.new("RGB", img.size, (170, 205, 240))
    out.paste(img, (0, dy))
    return out


def test_a_tilted_side_yard_is_lined_up_again():
    base = _side_scene()
    raw = jpeg(_tilted(_side_scene(planted=True), 60))                  # 10% lower: beyond the usual range
    image, fit = align.match_to(base, raw, wide=True)
    assert abs(fit["dy"] + 60) < 8 and abs(fit["dx"]) < 8 and fit["agreement"] >= align.SAME_SCENE
    other = align.match_to(base, jpeg(scene().resize(base.size)), wide=True)[1]
    assert other["agreement"] < align.SAME_SCENE


def _render(monkeypatch, base, raw, area_name, yard):
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (raw, "image/png"))
    monkeypatch.setattr(worker, "gemini_instruction", lambda *a, **k: "draw")
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    return worker.render_with_review(align.to_jpeg(base), prefs(area=area_name), base=base, yard={"areas": yard})


def test_a_side_yard_with_a_tilted_camera_passes_and_isnt_patched(monkeypatch):
    base = _side_scene()
    yard = [[[290, 220], [470, 220], [950, 700], [90, 700]]]
    raw = jpeg(_tilted(_side_scene(planted=True, sunny=True), 60))
    image, quality = _render(monkeypatch, base, raw, "side", yard)
    assert quality["passed"] and quality["renders"] == 1 and not quality.get("moved") and not quality.get("yard_only")
    fence = Image.open(io.BytesIO(image)).convert("RGB").getpixel((400, 110))
    assert fence[0] > 120                                               # Gemini's sunny fence, not the photo's


def _brief(zones, strip=True):
    p = {**prefs(), "style": "california_native", "lawn": "replace_all", "colors": "no_pref", "change": "makeover",
         "curb_strip": strip}
    return worker.gemini_instruction(p, {"zones": zones})


def test_a_strip_the_plan_forgot_is_still_planted():
    bed = {"where": "Bare ground left of the front walk", "design": "a drift of agaves in dark mulch"}
    strip = {"where": "Parkway strip by the street", "design": "a row of blue fescue in dark mulch"}
    assert options.PLANT_THE_STRIP in _brief([bed])
    assert options.PLANT_THE_STRIP not in _brief([bed, strip])
    assert options.PLANT_THE_STRIP not in _brief([bed], strip=False)
    assert options.PLANT_THE_STRIP not in _brief([bed], strip=None)
    assert "18 inches" in options.CURB_RULE and "in front of another house" in gemini.SEGMENT_PROMPT
