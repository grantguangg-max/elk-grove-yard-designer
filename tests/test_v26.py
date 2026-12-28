"""v26 (ADR-0032): Nano Banana 3, a brief written from the homeowner's photo, the picture shown as it was
drawn, and code that measures what may not change instead of pasting it back."""
import io
import json
from pathlib import Path

import pytest
from conftest import BUCKET
from PIL import Image, ImageDraw
from test_paving import H, W, _noise, jpeg, scene
from test_v25 import FIT, GOOD, YARD, box
from test_worker import DESIGN_ID, design, item, run  # noqa: F401

import align
import area
import compose
import estimate
import gemini
import options
import worker

ROOT = Path(__file__).resolve().parents[1]


def prefs(**kw):
    return {"features": [], "notes": "", "keep": [], "area": "front", "style": "california_native",
            "lawn": "replace_all", "colors": "no_pref", "change": "makeover",
            "labels": {"style": "California native", "area": "Front yard", "features": []}, **kw}


SEEN = {
    "preserve": ["the single-story tan stucco house with its brown shingle roof and white two-car garage door",
                 "the big ash tree at the left edge", "the narrow concrete path along the house from the porch to the driveway",
                 "the driveway from the garage to the sidewalk", "the wooden side fence on the right"],
    "change_area": "only the dry lawn between the driveway and the ash tree",
    "picture": "Beside the driveway a loose drift of gray-green Cleveland sage with purple flowers rises behind low "
               "tufts of blue fescue. Under the ash tree, dark green manzanita spreads over brown bark mulch.",
    "zones": [{"where": "bed beside the driveway", "design": "7 Cleveland sage, 1 gallon, 36 inches apart"}],
}


# ---------- the model ----------

def test_the_engine_runs_on_nano_banana_3():
    context = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
    assert context["geminiModel"] == "gemini-nano-banana-3"


def test_a_model_served_at_the_beta_address_is_found_once(monkeypatch):
    monkeypatch.setitem(gemini._image_api, "url", None)
    asked = []

    def post(model, body, timeout, api=gemini.API):
        asked.append(api)
        if api == gemini.API:
            raise gemini.GeminiError("HTTP 404: not found")
        return {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": "aW1n"}}]}}]}
    monkeypatch.setattr(gemini, "_post", post)
    assert gemini.edit_image(b"photo", "do it")[0] == b"img"
    assert gemini.edit_image(b"photo", "do it")[0] == b"img"
    assert asked == [gemini.API, gemini.API_BETA, gemini.API_BETA]


def test_other_errors_are_not_tried_at_the_beta_address(monkeypatch):
    monkeypatch.setitem(gemini._image_api, "url", None)
    asked = []

    def post(*a, api=gemini.API, **k):
        asked.append(api)
        raise gemini.GeminiError("HTTP 403: key")
    monkeypatch.setattr(gemini, "_post", post)
    with pytest.raises(gemini.GeminiError):
        gemini.edit_image(b"photo", "do it")
    assert asked == [gemini.API]


# ---------- the brief ----------

def test_the_brief_names_what_this_photo_shows():
    text = worker.gemini_instruction(prefs(), SEEN)
    for thing in SEEN["preserve"]:
        assert thing in text
    assert "CHANGE: only the dry lawn between the driveway and the ash tree." in text
    assert SEEN["picture"] in text and "36 inches apart" not in text       # the artist's picture, not the plant order
    assert "at the front door, at their full width" not in text
    assert len(text.split()) < 550                                         # it used to be about 1,400 words


def test_a_plan_that_names_too_little_falls_back_on_the_standard_list():
    text = worker.gemini_instruction(prefs(), {**SEEN, "preserve": ["the white SUV"], "picture": "", "change_area": "the lawn"})
    assert "the white SUV" in text and all(k in text for k in worker.STANDARD_KEEP)
    assert "bed beside the driveway: 7 Cleveland sage" in text
    assert "only the lawn, beds and bare ground of this front yard" in text


def test_the_homeowners_kept_plants_and_walks_are_always_named():
    text = worker.gemini_instruction(prefs(keep=["Mailbox"]), SEEN, plants={
        "keep": ["rosemary hedge under the window"], "walks": ["brick step by the porch"], "replace": ["dead juniper"]})
    keep = text.split("CHANGE:")[0]
    assert "rosemary hedge under the window" in keep and "brick step by the porch" in keep and "the mailbox" in keep
    assert "dead juniper" not in keep and "dead juniper" in text


def test_the_planner_is_asked_to_describe_the_photo(design):  # noqa: F811
    run()
    plan = design["calls"]["plan"]
    for key in ('"preserve"', '"change_area"', '"picture"', '"screening_plants"'):
        assert key in plan


def test_objects_nobody_asked_for_leave_the_picture_text_too():
    plan = worker.clean_plan({**SEEN, "picture": SEEN["picture"] + " A copper birdbath stands in the middle."}, prefs())
    assert "birdbath" not in plan["picture"] and "Cleveland sage" in plan["picture"]


# ---------- back yards ----------

def test_a_back_yard_is_a_place_to_sit_not_a_second_front_yard():
    back = prefs(area="back", labels={"style": "California native", "area": "Back yard", "features": []})
    text = worker.gemini_instruction(back, SEEN)
    assert options.BACK_RULE in text and "furniture" in options.nothing_else(back)
    asked = {**back, "features": ["patio_seating"]}
    text = worker.gemini_instruction(asked, SEEN)
    assert options.BACK_LIVING["patio_seating"] in text and "furniture" not in options.nothing_else(asked)
    assert options.BACK_RULE not in worker.gemini_instruction(prefs(), SEEN)


def test_what_was_asked_for_is_never_on_the_list_of_what_not_to_add():
    assert "lights" in options.nothing_else(prefs()) and "birdbaths" in options.nothing_else(prefs())
    text = options.nothing_else(prefs(features=["lighting", "fire_pit"], notes="a birdbath by the roses"))
    assert "lights" not in text and "furniture" not in text and "birdbaths" not in text and "fences" in text


def test_the_form_suggests_a_patio_for_a_back_yard_but_never_adds_one():
    page, code = (ROOT / "web" / "design.html").read_text(), (ROOT / "web" / "design.js").read_text()
    assert page.count('id="back-hint"') == 1 and page.index('id="back-hint"') < page.index('id="area-set" hidden')
    hint = code.split("function updateBackHint()")[1].split("\n  }\n")[0]
    assert "It adds to the cost estimate" in hint and ".checked = " not in hint


# ---------- measuring instead of pasting ----------

def planted(base):
    """A good design: plants on the lawn and in the strip, everything else as it was."""
    out = base.copy()
    d = ImageDraw.Draw(out)
    _noise(d, (0, 304, 496, 396), (110, 70, 130), 30, 9)
    _noise(d, (0, 434, W, 466), (110, 70, 130), 30, 7)
    return out


def facts(design_image, **kw):
    return compose.fidelity(scene(), jpeg(design_image), YARD, FIT, **kw)


def test_a_good_picture_measures_clean():
    f = facts(planted(scene()))
    assert not f["moved"] and f["edges"] >= compose.EDGES_GOOD and f["covered"] <= compose.PAVING_CLEAR and f["gone"] == []


def test_a_planted_over_driveway_is_measured():
    bad = planted(scene())
    _noise(ImageDraw.Draw(bad), (500, 300, 640, 400), (70, 120, 50), 35, 4)
    f = facts(bad)
    assert f["covered"] > compose.PAVING_COVERED
    r = worker.measured(GOOD, f, [])                       # the reviewer had passed it
    assert not worker.passed(r) and worker.failed_checks(r) == ["paving_preserved"]


def test_a_redrawn_house_is_measured():
    bad = planted(scene())
    d = ImageDraw.Draw(bad)
    d.rectangle((0, 60, W, 300), fill=(150, 190, 120))
    for x in range(20, W, 60):
        d.rectangle((x, 90, x + 25, 280), fill=(60, 50, 90))
    f = facts(bad)
    assert f["edges"] < compose.EDGES_BAD and not worker.passed(worker.measured(GOOD, f, []))


def test_a_replaced_hedge_is_named_and_a_kept_one_is_not():
    base = scene()
    _noise(ImageDraw.Draw(base), (80, 250, 300, 300), (50, 90, 40), 30, 3)
    hedge = [{"label": "hedge under the window", "points": box(80, 250, 300, 300)}]
    kept = planted(base)
    same = compose.fidelity(base, jpeg(kept), YARD, FIT, kept=hedge)
    _noise(ImageDraw.Draw(kept), (80, 250, 300, 300), (220, 150, 190), 30, 8, step=5)
    lost = compose.fidelity(base, jpeg(kept), YARD, FIT, kept=hedge)
    assert same["gone"] == [] and lost["gone"] == ["hedge under the window"]
    r = worker.measured(GOOD, lost, [])
    assert not worker.passed(r) and worker.can_touch_up(r)
    assert "hedge under the window" in worker.touch_up_instruction(r, prefs())


def test_without_paving_to_measure_the_reviewer_decides():
    lawn = Image.new("RGB", (W, H), (90, 140, 60))
    f = compose.fidelity(lawn, jpeg(lawn), YARD, FIT)
    assert f["covered"] is None
    assert not worker.passed(worker.measured({**GOOD, "paving_preserved": False}, f, []))
    assert compose.fidelity(scene(), jpeg(scene()), YARD, FIT, street=False)["covered"] is None


def test_clear_paving_overrules_a_false_alarm_but_not_the_way_to_the_door():
    f = facts(planted(scene()))
    assert worker.passed(worker.measured({**GOOD, "paving_preserved": False, "outside_preserved": False}, f, []))
    assert not worker.passed(worker.measured({**GOOD, "entry_clear": False}, f, ["walk to the porch"]))
    assert not worker.passed(worker.measured({**GOOD, "added_objects": True}, f, []))
    assert worker.measured(None, f, []) is None and worker.measured(GOOD, {}, []) == GOOD


# ---------- the picture as drawn ----------

def test_nothing_from_the_photo_is_mixed_into_the_picture(monkeypatch):
    base = scene()
    drawn = planted(base)
    ImageDraw.Draw(drawn).ellipse((150, 130, 264, 220), fill=(230, 120, 160))       # a new crown before the wall
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (jpeg(drawn), "image/jpeg"))
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    image, quality = worker.render_with_review(align.to_jpeg(base), prefs(), SEEN, base=base, yard={"areas": YARD, "plants": []})
    out = Image.open(io.BytesIO(image)).convert("RGB")
    assert quality["passed"] and quality["renders"] == 1
    assert all(abs(a - b) < 25 for a, b in zip(out.getpixel((207, 175)), (230, 120, 160)))
    diff = [abs(a - b) for x in range(20, W, 40) for y in range(20, H, 40)
            for a, b in zip(out.resize(base.size).getpixel((x, y)), drawn.getpixel((x, y))) if y < 290]
    assert sum(diff) / len(diff) < 4


def test_a_bad_first_picture_is_fixed_from_the_photo_and_only_once(monkeypatch):
    base = scene()
    bad = planted(base)
    _noise(ImageDraw.Draw(bad), (500, 300, 640, 400), (70, 120, 50), 35, 4)
    sent, pictures = [], [bad, planted(base)]

    def edit(photo, instruction, extra_images=(), **k):
        sent.append((instruction, list(extra_images)))
        return jpeg(pictures.pop(0)), "image/jpeg"
    monkeypatch.setattr(gemini, "edit_image", edit)
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))          # it sees nothing wrong either time
    photo = align.to_jpeg(base)
    _image, quality = worker.render_with_review(photo, prefs(), SEEN, base=base, yard={"areas": YARD, "plants": []})
    assert quality["passed"] and quality["renders"] == 2 and quality["settings"] == "gemini (touch-up)"
    assert "Plants or beds cover paving" in sent[1][0] and sent[1][1] == [photo]
    assert float(quality["covered"]) <= compose.PAVING_CLEAR


def test_a_painted_area_still_keeps_the_photo_everywhere_else(design):  # noqa: F811
    """The homeowner drew the line there, so that route keeps pasting the photo back outside it."""
    mask = Image.new("L", (1024, 768), 0)
    mask.paste(255, (0, 500, 1024, 768))
    design["s3"].put_object(Bucket=BUCKET, Key="clean/masks/p.png", Body=area.to_png(mask))
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET mask_key = :m, route = :r",
                                ExpressionAttributeValues={":m": "clean/masks/p.png", ":r": "mark"})
    run()
    done = item(design)
    assert done["status"] == "done" and done["quality"]["marked"] is True and "edges" not in done["quality"]
    before, after = (Image.open(io.BytesIO(design["s3"].get_object(Bucket=BUCKET, Key=done[k])["Body"].read())).convert("RGB")
                     for k in ("before_key", "design_key"))
    assert all(abs(a - b) < 14 for a, b in zip(before.getpixel((500, 200)), after.getpixel((500, 200))))
    assert after.getpixel((500, 700))[0] > 150


# ---------- v26.1: what the first real run showed ----------

@pytest.mark.parametrize("text", [
    "Two-story modern stucco house with a gray garage door; the young tree on the right; the concrete driveway",
    "Two-story modern stucco house with a gray garage door.\nThe young tree on the right.\nThe concrete driveway.",
    "Two-story modern stucco house with a gray garage door. The young tree on the right. The concrete driveway.",
])
def test_a_keep_list_sent_as_one_text_is_read_as_a_list(text):
    plan = worker.clean_plan({**SEEN, "preserve": text, "screening_plants": "large shrub by the porch window"}, prefs())
    assert len(plan["preserve"]) == 3 and plan["screening_plants"] == ["large shrub by the porch window"]
    brief = worker.gemini_instruction(prefs(), plan)
    assert "same size: Two-story modern stucco house with a gray garage door; " in brief and "T; w; o" not in brief


def test_odd_answers_never_break_the_keep_list():
    assert worker.as_list(None) == [] and worker.as_list("") == [] and worker.as_list(7) == []
    assert worker.as_list(["a tree", "", 3]) == ["a tree", "3"] and worker.as_list({"house": "tan"}) == ["house: tan"]
    one = worker.gemini_instruction(prefs(), {**SEEN, "preserve": "Tan stucco house with a dark roof"})
    assert "Tan stucco house with a dark roof" in one and all(k in one for k in worker.STANDARD_KEEP)


def test_only_front_yards_talk_about_the_curb():
    yard = {"labels": ["backyard dirt lot"], "strip": False}
    assert worker.curb_strip(prefs(), yard) is False
    for where in ("back", "left"):
        p = prefs(area=where)
        assert worker.curb_strip(p, yard) is None
        assert "curb" not in worker.gemini_instruction({**p, "curb_strip": worker.curb_strip(p, yard)}, SEEN).split("CHANGE:")[1]


def test_the_second_drawing_keeps_the_furniture_that_was_asked_for():
    back = prefs(area="back", features=["patio_seating"])
    fix = worker.touch_up_instruction({**GOOD, "added_objects": True}, back)
    assert "These were asked for and stay: a paved patio with its table, chairs or benches." in fix
    assert "asked for and stay" not in worker.touch_up_instruction({**GOOD, "added_objects": True}, prefs())


def test_the_planner_hears_the_back_yard_rule_too(monkeypatch):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: asked.append(question) or {})
    cost = {"low": 1, "high": 2, "budget": "$5,000-$15,000", "over_budget": False}
    for where in ("back", "front"):
        full = options.validate_prefs({"area": where, "sqft": 700, "style": "california_native", "lawn": "no_lawn",
                                       "change": "makeover", "budget": "5k_15k", "sun": "full_sun"}, [])
        worker.make_plan(b"p", full, cost, "")
    assert options.BACK_RULE in asked[0] and options.BACK_RULE not in asked[1]
    assert "never in the middle or in front of a door" in options.BACK_RULE


def test_a_weed_is_not_a_plant_to_keep():
    square = [[100, 100], [200, 100], [200, 200], [100, 200]]
    found = area.clean_polygons([{"kind": "plant", "label": "small weed in the dirt on the right", "mask": square},
                                 {"kind": "plant", "label": "milkweed by the fence", "mask": square},
                                 {"kind": "area", "label": "bare soil with weeds", "mask": square}])
    assert [f["label"] for f in found] == ["milkweed by the fence", "bare soil with weeds"]


def dirt_yard(middle=None):
    """A back yard: house and fence behind, lumpy dirt in front; new beds along the edges when `middle` is given."""
    img = Image.new("RGB", (W, H), (120, 170, 230))
    d = ImageDraw.Draw(img)
    d.rectangle((60, 60, 680, 230), fill=(196, 178, 146))
    d.rectangle((200, 120, 300, 230), fill=(60, 60, 66))
    _noise(d, (0, 230, W, H), (170, 135, 95), 34, 21, step=4)
    if middle:
        _noise(d, (0, 230, 110, H), (70, 120, 60), 34, 22, step=4)
        _noise(d, (W - 110, 230, W, H), (110, 70, 130), 34, 23, step=4)
        if middle == "finished":
            d.rectangle((110, 236, W - 110, H), fill=(196, 170, 120))
    return img


def test_bare_dirt_left_in_the_middle_is_measured_and_finished(monkeypatch):
    base, lot = dirt_yard(), [box(0, 232, W, H)]
    left, done = (compose.fidelity(base, jpeg(dirt_yard(m)), lot, FIT, street=False)["old_ground"] for m in ("left", "finished"))
    assert left > compose.GROUND_LEFT > 0.1 >= done
    sent, pictures = [], [dirt_yard("left"), dirt_yard("finished")]
    monkeypatch.setattr(gemini, "edit_image", lambda photo, text, **k: (sent.append(text), (jpeg(pictures.pop(0)), "image/jpeg"))[1])
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))               # it passed the real one
    back = prefs(area="back", lawn="no_lawn")
    _image, quality = worker.render_with_review(align.to_jpeg(base), back, SEEN, base=base, yard={"areas": lot, "plants": []})
    assert quality["passed"] and quality["renders"] == 2 and "Finish all of it" in sent[1]
    assert "No bare dirt" in sent[0]


def test_ground_that_may_stay_is_not_measured(monkeypatch):
    base, lot = dirt_yard(), [box(0, 232, W, H)]
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (jpeg(dirt_yard("left")), "image/jpeg"))
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    for p in (prefs(area="back", lawn="replace_part"), prefs(area="back", lawn="no_lawn", change="refresh"),
              prefs(area="left", lawn="no_lawn")):
        _image, quality = worker.render_with_review(align.to_jpeg(base), p, SEEN, base=base, yard={"areas": lot, "plants": []})
        assert quality["passed"] and quality["renders"] == 1 and "old_ground" not in quality
        assert "No bare dirt" not in worker.gemini_instruction(p, SEEN)


# ---------- v26.2: the reviewer names what was added, the code decides ----------

def reviewed(monkeypatch, added, p):
    monkeypatch.setattr(worker.ai, "ask_json", lambda *a, **k: {**GOOD, "added_objects": added})
    return worker.review(b"a", b"b", p, SEEN)


def test_furniture_on_a_patio_that_was_asked_for_passes(monkeypatch):
    seats = ["wooden dining table on the patio", "wooden chairs by the door"]
    asked, unasked = prefs(area="back", features=["patio_seating"]), prefs(area="back")
    assert worker.passed(reviewed(monkeypatch, seats, asked))
    r = reviewed(monkeypatch, seats, unasked)
    assert not worker.passed(r) and "Remove: wooden dining table on the patio; wooden chairs by the door." \
        in worker.touch_up_instruction(r, unasked)
    r = reviewed(monkeypatch, seats + ["utility box by the chairs"], asked)
    assert not worker.passed(r) and r["added_names"] == ["utility box by the chairs"]


@pytest.mark.parametrize("name,features,notes,added", [
    ("path light by the lawn", [], "", True), ("path light by the lawn", ["lighting"], "", False),
    ("three granite boulders", [], "", False), ("metal edging along the bed", [], "", False), ("tree stake", [], "", True),
    ("stone seat wall", [], "", True), ("round fire pit with chairs", ["fire_pit"], "", False), ("birdbath", [], "", True),
    ("birdbath near the roses", [], "a birdbath by the roses", False), ("raised wooden planter box", ["vegetable_beds"], "", False),
    ("none", [], "", False), ("", [], "", False),
    ("decomposed granite path from sidewalk to porch", [], "", False), ("tan path with steel edging", [], "", False),
    ("brick pathway to front door", [], "", False), ("decomposed granite strip", [], "", False), ("dry creek bed", [], "", False), ("path light from a kit", [], "", True),
    ("wooden bench with steel edging", [], "", True), ("fence from the garage to the walk", [], "", True),
])
def test_what_counts_as_an_added_object(name, features, notes, added):
    assert bool(options.truly_added([name], prefs(features=features, notes=notes))) is added


def test_an_older_yes_or_no_answer_still_counts(monkeypatch):
    assert not worker.passed(reviewed(monkeypatch, True, prefs())) and worker.passed(reviewed(monkeypatch, False, prefs()))
    assert worker.passed(reviewed(monkeypatch, [], prefs())) and worker.settle_objects(None, prefs()) is None
    assert not worker.passed(reviewed(monkeypatch, "metal arbor", prefs()))        # one text instead of a list


def test_a_strip_that_is_not_there_leaves_the_whole_brief():
    yard = {"labels": ["front lawn"], "strip": False}
    plan = worker.clean_plan({**SEEN, "change_area": "only the two lawn areas, the bed along the house, and the narrow strip between sidewalk and curb",
                              "picture": SEEN["picture"] + " The narrow curb strip holds a single drift of low Lomandra."}, prefs(), yard)
    text = worker.gemini_instruction({**prefs(), "curb_strip": False}, plan)
    assert "Lomandra" not in text and "narrow strip" not in text
    assert "CHANGE: only the two lawn areas, the bed along the house." in text and "Cleveland sage" in text


def test_a_long_phrase_ends_at_a_comma():
    assert worker._phrase("tan house, dark roof, white garage door", 30) == "tan house, dark roof"
    assert worker._phrase("a short one.") == "a short one"


# ---------- v26.3: a walk nobody asked for, and plants the planner didn't know about ----------

def with_walk():
    """The good design plus a smooth concrete walk from the house over the old lawn to the sidewalk."""
    out = planted(scene())
    ImageDraw.Draw(out).rectangle((300, 300, 380, 400), fill=(202, 202, 198))
    return out


def test_a_new_concrete_walk_is_measured_and_taken_out(monkeypatch):
    base = scene()
    assert facts(planted(scene()))["new_paving"] <= 0.0005 and facts(with_walk())["new_paving"] > compose.NEW_PAVING
    sent, pictures = [], [with_walk(), planted(base)]
    monkeypatch.setattr(gemini, "edit_image", lambda photo, text, **k: (sent.append(text), (jpeg(pictures.pop(0)), "image/jpeg"))[1])
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    _image, quality = worker.render_with_review(align.to_jpeg(base), prefs(), SEEN, base=base, yard={"areas": YARD, "plants": []})
    assert quality["passed"] and quality["renders"] == 2 and quality["settings"] == "gemini (touch-up)"
    assert options.NO_NEW_PAVING in sent[0] and "Take out the new paved walk" in sent[1]


@pytest.mark.parametrize("extra,plan", [({"features": ["path_walkway"]}, SEEN), ({"features": ["patio_seating"]}, SEEN), ({}, {
    **SEEN, "zones": [{"where": "middle of the lawn", "design": "five oversized concrete pavers in dark gravel"}]})])
def test_paving_that_was_asked_for_or_planned_is_fine(monkeypatch, extra, plan):
    base = scene()
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (jpeg(with_walk()), "image/jpeg"))
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    _image, quality = worker.render_with_review(align.to_jpeg(base), prefs(**extra), plan, base=base, yard={"areas": YARD, "plants": []})
    assert quality["passed"] and quality["renders"] == 1 and "new_paving" not in quality
    assert options.NO_NEW_PAVING not in worker.gemini_instruction(prefs(**extra), plan)


def test_a_back_yard_may_have_a_paved_middle():
    assert options.may_add_paving(prefs(area="back")) and not options.may_add_paving(prefs(), SEEN)


def test_a_walk_nobody_asked_for_is_explained_to_the_homeowner():
    r = {**GOOD, "new_paving": True}
    assert not worker.passed(r) and worker.failed_checks(r) == ["new_paving"] and worker.can_touch_up(r)
    assert worker.friendly_note(r) == "The picture shows a new walk that you didn't ask for. It isn't in the cost."
    assert worker.score(r) < worker.score(GOOD)


def test_the_planner_is_told_which_plants_stay():
    yard = {"labels": ["front lawn"], "plants": [{"label": "large bush near the garage corner", "points": []}]}
    text = worker.yard_block(yard)
    assert "Plants the homeowner keeps, exactly where they are: large bush near the garage corner." in text
    assert "Yard areas in this photo: front lawn" in text and "homeowner keeps" not in worker.yard_block({"labels": ["front lawn"]})
    assert worker.yard_block({"plants": yard["plants"]}).startswith("Plants the homeowner keeps") and worker.yard_block(None) == ""


def test_ground_that_will_change_is_never_on_the_keep_list():
    seen = SEEN["preserve"] + ["Bare soil yard area filling remainder of space", "Patchy lawn with bare spots on both sides of the walk",
                               "Bare-trunked oak in the front yard", "the dry-stacked stone wall by the lawn"]
    keep = worker.gemini_instruction(prefs(), {**SEEN, "preserve": seen}).split("CHANGE:")[0]
    assert "Bare soil" not in keep and "Patchy lawn" not in keep
    assert "dry-stacked stone wall" in keep and "the driveway from the garage" in keep


# ---------- v26.4: the first design on the live site ----------

PART = {"lawn": "replace_part", "change": "balanced"}
LAWN_YARD = {"areas": YARD, "plants": [], "labels": ["front lawn by the driveway", "strip by the curb"]}


def with_lawn():
    """New beds on the left, and mowed lawn on the right half."""
    out = planted(scene())
    _noise(ImageDraw.Draw(out), (250, 304, 496, 396), (95, 150, 60), 5, 12)
    return out


def drawn_by(monkeypatch, *pictures):
    sent, left = [], list(pictures)
    monkeypatch.setattr(gemini, "edit_image", lambda photo, text, **k: (sent.append(text), (jpeg(left.pop(0)), "image/jpeg"))[1])
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    return sent


def test_a_lawn_that_should_stay_is_asked_for_measured_and_drawn_again(monkeypatch):
    base = scene()
    assert facts(planted(base))["lawn"] < compose.LAWN_GONE < facts(with_lawn())["lawn"]
    sent = drawn_by(monkeypatch, planted(base), with_lawn())
    _image, quality = worker.render_with_review(align.to_jpeg(base), prefs(**PART), SEEN, base=base, yard=LAWN_YARD)
    assert quality["passed"] and quality["renders"] == 2 and quality["settings"] == "gemini (firmer)"      # a new start
    assert options.LAWN_STAYS["replace_part"] in sent[0] and "It took out the whole lawn." in sent[1]


@pytest.mark.parametrize("p,yard", [
    (prefs(), LAWN_YARD),                                                         # all of it goes
    (prefs(**PART), {**LAWN_YARD, "labels": ["groundcover by the porch"]}),        # there was no lawn
    (prefs(**PART, features=["synthetic_turf"]), LAWN_YARD),
])
def test_no_lawn_is_missed_where_none_should_be(monkeypatch, p, yard):
    base = scene()
    drawn_by(monkeypatch, planted(base))
    _image, quality = worker.render_with_review(align.to_jpeg(base), p, SEEN, base=base, yard=yard)
    assert quality["passed"] and quality["renders"] == 1 and "lawn" not in quality


def test_the_lawn_has_its_own_question_and_leaves_the_keep_list():
    names = ["Established lawn", "Front lawn (green)", "Artificial turf", "Oak tree on the lawn", "Front entry walk", "Ornamental grass"]
    assert options.without_lawn(names) == names[3:] and options.without_lawn(None) == []
    p = worker.settled(prefs(keep=names, **PART), {"labels": ["front lawn"], "strip": False})
    assert p["keep"] == names[3:] and p["curb_strip"] is False
    assert "established lawn" not in worker.gemini_instruction(p, SEEN)
    assert options.lawn_line(prefs()) == "" and "full size" in options.lawn_line(prefs(lawn="keep"))


def test_the_planner_hears_about_the_lawn_and_names_the_path(monkeypatch):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: asked.append(question) or {})
    cost = {"low": 1, "high": 2, "budget": "$5,000-$15,000", "over_budget": False}
    form = {"area": "front", "sqft": 700, "style": "california_native", "budget": "5k_15k", "sun": "full_sun", "change": "balanced"}
    worker.make_plan(b"p", options.validate_prefs({**form, "lawn": "replace_part", "features": ["path_walkway"]}, []), cost, "")
    worker.make_plan(b"p", options.validate_prefs({**form, "lawn": "replace_all"}, []), cost, "")
    assert options.LAWN_STAYS["replace_part"] in asked[0] and '"new_path"' in asked[0]
    assert "The lawn:" not in asked[1] and '"new_path"' not in asked[1]


GRANITE = "a 4 ft wide path of warm tan decomposed granite with steel edging, from the sidewalk to the porch steps"


def test_the_new_path_is_drawn_in_the_plans_material(monkeypatch):
    base, p = scene(), prefs(features=["path_walkway"])
    sent = drawn_by(monkeypatch, with_walk(), planted(base))
    _image, quality = worker.render_with_review(align.to_jpeg(base), p, {**SEEN, "new_path": GRANITE}, base=base, yard=LAWN_YARD)
    assert quality["passed"] and quality["renders"] == 2 and quality["settings"] == "gemini (touch-up)"
    assert f"The new path the homeowner asked for: {GRANITE}. Draw it in exactly this material" in sent[0]
    assert f"Draw the new path as {GRANITE}." in sent[1]
    r = worker.measured(GOOD, {"new_paving": 0.01, "path": GRANITE}, [])
    assert worker.failed_checks(r) == ["wrong_path"] and "different material" in worker.friendly_note(r)


def test_the_paths_material_is_found_in_the_zones_when_it_is_not_named():
    p = prefs(features=["path_walkway"])
    zones = [{"where": "bed left of the front walk", "design": "5 sage in bark mulch along the walk. More."},
             {"where": "front entry path", "design": "New 4 ft wide path of decomposed granite with steel edging, straight. Clear."}]
    assert options.new_path(p, {"zones": zones[1:]}) == "New 4 ft wide path of decomposed granite with steel edging, straight"
    assert options.loose_path(p, {"zones": zones[1:]})
    assert options.loose_path(p, {"new_path": "a 4 ft wide walk of concrete pavers in gravel"}) == ""
    assert options.new_path(prefs(), {"new_path": GRANITE}) == "" and options.new_path(p, {}) == ""
    assert "Entry walk:" in worker.gemini_instruction(p, {})                       # no material named: the general rule


def test_the_photo_check_never_offers_the_lawn_to_keep():
    import photo_check
    out = photo_check.decide({"is_yard": True, "area_guess": "front", "sqft_low": 400, "sqft_high": 600, "has_lawn": True,
                              "keep_candidates": ["Large shade tree", "Established lawn", "Front walk"]})
    assert out["prefill"]["keep_candidates"] == ["Large shade tree", "Front walk"]


def test_the_test_set_can_use_the_websites_own_choices(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import os
    from unittest import mock
    with mock.patch.dict(os.environ):
        import run_test_set
    found = {"check": {"prefill": {"area": "front", "sqft_low": 200, "sqft_high": 320, "has_lawn": True, "entry_walk": "narrow",
                                   "keep_candidates": ["Front walk"]}}, "outlines": []}
    site = run_test_set.choices(found, "california_native", (W, H), website=True)
    assert (site["lawn"], site["change"], site["features"]) == ("replace_part", "balanced", ["path_walkway"])
    plain = run_test_set.choices(found, "california_native", (W, H))
    assert (plain["lawn"], plain["change"], plain["features"]) == ("replace_all", "makeover", [])


def test_the_summary_line_follows_the_match_switch():
    code = (ROOT / "web" / "design.js").read_text().split("function setMatch(on)")[1].split("\n  }\n")[0]
    assert code.count("renderChosen();") == 2 == code.count("updateMoreSummary();")


# ---------- v26.5: a false alarm about the garage, and a walk that doesn't reach the sidewalk ----------

DOOR = box(520, 180, 680, 296)


def garage_scene():
    """The usual scene with a paneled garage door, and a bush beside it that the homeowner keeps."""
    base = scene()
    d = ImageDraw.Draw(base)
    d.rectangle((520, 180, 680, 296), fill=(236, 232, 220))
    for y in range(200, 296, 24):
        d.line((520, y, 680, y), fill=(120, 116, 108), width=3)
    _noise(d, (400, 210, 500, 298), (90, 110, 60), 34, 31)
    return base


BUSH = {"label": "large bush near the garage corner", "points": box(400, 210, 500, 298)}
GARAGE_YARD = {"areas": YARD, "plants": [BUSH], "labels": ["front lawn"], "garage": [DOOR], "all_plants": [BUSH["points"]]}


def without_the_bush(base):
    out = planted(base)
    _noise(ImageDraw.Draw(out), (400, 210, 500, 298), (190, 120, 150), 34, 32, step=6)
    return out


def test_a_clear_garage_is_measured_and_only_the_lost_bush_is_put_back(monkeypatch):
    base = garage_scene()
    sent, pictures = [], [without_the_bush(base), planted(base)]
    monkeypatch.setattr(gemini, "edit_image", lambda photo, text, **k: (sent.append(text), (jpeg(pictures.pop(0)), "image/jpeg"))[1])
    # The live reviewer's words, both times.
    monkeypatch.setattr(worker, "review", lambda *a, **k: {**GOOD, "garage_preserved": False, "issues": "Driveway blocked by plantings"})
    _image, quality = worker.render_with_review(align.to_jpeg(base), prefs(), SEEN, base=base, yard=GARAGE_YARD,
                                                plants={"keep": [BUSH["label"]]})
    assert quality["passed"] and quality["renders"] == 2 and quality["settings"] == "gemini (touch-up)"     # not started over
    assert "Put these back exactly as they are in the second image" in sent[1] and BUSH["label"] in sent[1]
    assert "Driveway blocked" not in sent[1]


def test_a_garage_behind_new_plants_fails_whatever_the_reviewer_says():
    base = garage_scene()
    bad = planted(base)
    _noise(ImageDraw.Draw(bad), (520, 200, 680, 298), (70, 120, 50), 40, 33, step=5)
    f = compose.fidelity(base, jpeg(bad), YARD, FIT, garage=[DOOR])
    assert f["garage"] is False and "garage_preserved" in worker.failed_checks(worker.measured(GOOD, f, []))
    assert compose.fidelity(base, jpeg(planted(base)), YARD, FIT, garage=[DOOR])["garage"] is True
    assert compose.fidelity(base, jpeg(planted(base)), YARD, FIT)["garage"] is None


def test_plants_on_the_driveway_are_not_excused_by_a_good_garage_door():
    r = worker.measured({**GOOD, "garage_preserved": False}, {"garage": True, "covered": 0.02, "street": True, "edges": 0.95}, [])
    assert not r["garage_preserved"] and not r["paving_preserved"]


def outline(kind, label, points):
    return {"kind": kind, "label": label, "points": points}


def test_a_walk_that_stops_in_the_lawn_never_reaches_the_sidewalk_in_the_brief():
    lawn, strip = outline("area", "front lawn", box(0, 580, 800, 870)), outline("area", "strip by the curb", box(0, 900, 800, 960))
    short = [lawn, strip, outline("walk", "walkway leading to the front door", box(380, 560, 600, 627))]
    full = [lawn, strip, outline("walk", "front walk", box(380, 560, 600, 865))]
    assert area.walk_ends_early(short) is True and area.walk_ends_early(full) is False and area.walk_ends_early([lawn]) is None
    yard = worker.yard_from(short)
    assert "does not reach the sidewalk" in worker.yard_block(yard) and "does not reach" not in worker.yard_block(worker.yard_from(full))
    assert "does not reach" not in worker.yard_block(yard, front=False)
    said = ["the tan house", "Concrete front walk from sidewalk to porch steps", "Concrete sidewalk and curb along the street",
            "the short walk from the porch to the driveway"]
    plan = worker.clean_plan({**SEEN, "preserve": list(said)}, prefs(), yard)
    assert plan["preserve"] == [said[0], said[2], said[3]]
    assert worker.clean_plan({**SEEN, "preserve": list(said)}, prefs(), worker.yard_from(full))["preserve"] == said


def test_clearing_the_door_leaves_the_path_that_was_asked_for():
    r = {**GOOD, "entry_clear": False}
    assert "The new path to the door was asked for" in worker.touch_up_instruction(r, prefs(features=["path_walkway"]))
    assert "The new path to the door" not in worker.touch_up_instruction(r, prefs())


# ---------- v26.6: a new tree in front of a kept bush, and a price for the planted part only ----------

def test_the_planner_and_the_brief_keep_new_trees_away_from_a_kept_plant():
    text = worker.yard_block(GARAGE_YARD)
    assert "large bush near the garage corner (middle of the photo)" in text and "Plan a new tree there or plan none" in text
    brief = worker.gemini_instruction(prefs(), SEEN, plants={"keep": [BUSH["label"]]})
    assert "still shows each of these in full" in brief and "leave that tree out" in brief
    assert "still shows each of these" not in worker.gemini_instruction(prefs(), SEEN, plants={"keep": []})
    assert [worker._where([[x, 100], [x + 100, 100], [x, 200], [x + 100, 200]]) for x in (50, 450, 850)] == ["left", "middle", "right"]


def test_a_tree_drawn_over_the_kept_bush_is_taken_out_instead_of_starting_over():
    # The live measurements of v26.5: the tree half hid the garage door, so the door itself said nothing.
    facts = {"gone": [BUSH["label"]], "garage": None, "covered": 0.0011, "edges": 0.97, "street": True}
    r = worker.measured({**GOOD, "garage_preserved": False, "issues": "gravel path replacing original concrete"}, facts, [])
    assert not worker.passed(r) and worker.can_touch_up(r)
    text = worker.touch_up_instruction(r, prefs())
    assert BUSH["label"] in text and "trunk and branches" in text and "Show the garage door" in text
    assert "gravel path replacing" not in text
    # Without a lost plant a garage problem still starts over.
    assert not worker.can_touch_up(worker.measured({**GOOD, "garage_preserved": False}, {**facts, "gone": []}, []))
    # And a house that changed too starts over, with the lost plant named.
    worse = {**r, "house_preserved": False}
    assert not worker.can_touch_up(worse) and BUSH["label"] in worker.retry_emphasis(worse, prefs())


def cost_prefs(**kw):
    return {"sqft": 470, "area": "front", "style": "california_native", "change": "balanced", "lawn": "replace_part",
            "budget": "5k_15k", "features": ["path_walkway"], **kw}


def test_the_estimate_prices_only_the_part_that_is_planted():
    got = estimate.compute(cost_prefs())
    assert (got["low"], got["high"], got["planted_sqft"]) == (5000, 11500, 329)
    assert "about 330 sq ft (the lawn that stays isn't counted)" in got["basis"]
    planted_part = {lawn: estimate.planted_sqft(cost_prefs(sqft=1000, lawn=lawn)) for lawn in options.LAWN}
    assert planted_part == {"replace_all": 1000, "replace_part": 700, "keep": 400, "no_lawn": 1000}
    # With synthetic turf no lawn stays, so nothing is left out.
    assert estimate.planted_sqft(cost_prefs(sqft=1000, features=["synthetic_turf"])) == 1000


def test_a_design_made_before_keeps_parts_that_add_up_to_its_own_range():
    p = cost_prefs()
    now = estimate.compute(p)
    assert estimate.parts(p, now) == estimate.parts(p) and "(about 330 sq ft)" in estimate.parts(p)[0]["label"]
    old = estimate.parts(p, {"low": 6000, "high": 14500, "sqft": 470})
    assert old[0]["label"] == "Planting, mulch and materials"
    assert abs(sum(x["high"] for x in old) - 14500) <= 500 and abs(sum(x["low"] for x in old) - 6000) <= 500


# ---------- v26.7: the code decides whether a new tree has room, and sees a kept plant behind one ----------

def frame(left, top, right, bottom):
    """An outline in 0-1000, as the photo check saves it (box() takes pixels)."""
    return [[left, top], [right, top], [right, bottom], [left, bottom]]


# The outlines of the stucco test house, as boxes.
STUCCO = {"areas": [frame(10, 578, 854, 867)], "labels": ["front lawn area next to walkway and sidewalk"],
          "plants": [{"label": "large bush near the garage corner", "points": frame(463, 389, 638, 596)},
                     {"label": "shrub bed directly in front of the house", "points": frame(143, 420, 393, 575)},
                     {"label": "large mature tree in the front left yard", "points": frame(1, 2, 375, 641)}],
          "garage": [frame(597, 392, 873, 574)], "door": [frame(390, 413, 431, 550)]}
# What the planner wrote for it in the second v26.6 test: ten feet away, it said.
REDBUD = {"plants": [{"name": "Western redbud (Cercis occidentalis)"}, {"name": "Deer grass"}, {"name": "California fuchsia"}],
          "zones": [{"where": "Right side of the new path, in the open lawn area",
                     "design": "Focal point: 1 multi-trunk western redbud (15-gallon, 8 feet tall) set among 4 large weathered boulders; "
                               "surround with 6 deer grass (1-gallon, 2 feet apart) in a drift; boulders and redbud sit 10 feet from the "
                               "existing garage shrub"}],
          "focal_point": "A multi-trunk western redbud on the right side of the lawn.",
          "design_summary": "A native garden with a dry, sunny look. A redbud stands on the right.",
          "picture": "On the left, a low drift of silvery-green manzanita spreads beneath the mature shade tree. On the right, a "
                     "multi-trunk western redbud rises 15 feet among three boulders. The lawn stays as a green rectangle."}
LOW = {**REDBUD, "plants": [{"name": "Deer grass"}], "zones": [{"where": "right side", "design": "6 deer grass around 4 weathered boulders"}],
       "focal_point": "Weathered boulders.", "design_summary": "A low native garden.",
       "picture": "On the right, golden deer grass stands around four weathered boulders, in brown bark mulch under the mature tree."}


def test_the_outlines_say_where_a_new_tree_has_room():
    import trees
    assert trees.room(STUCCO) == []
    bush = {**STUCCO, "plants": STUCCO["plants"][:1], "garage": [], "door": []}
    assert trees.room(bush) == [(50, 323), (778, 854)]
    assert "between 5% and 32% or between 78% and 85%" in worker.yard_block(bush)
    assert trees.room({**STUCCO, "plants": []}) is None and trees.room(None) is None        # nothing stays: the general rules
    text = worker.yard_block(STUCCO)
    assert "Plan no new tree and no tall shrub at all" in text and "The homeowner asked for a tree" in worker.yard_block(STUCCO, asked=True)
    # Of a big tree only the trunk and the lower part can be hidden.
    big = [[0, 0], [1000, 0], [1000, 300], [560, 400], [560, 700], [440, 700], [440, 400], [0, 300]]
    assert trees.room({"areas": STUCCO["areas"], "plants": [{"label": "oak", "points": big}]}) == [(50, 300), (700, 854)]


def test_a_tree_the_homeowner_asked_for_is_known():
    import trees
    assert trees.asked(prefs(features=["shade_tree"])) and trees.asked(prefs(notes="I would like a small lemon tree."))
    assert trees.asked(prefs(plants=[{"name": "Crape myrtle", "type": "tree"}]))
    assert not trees.asked(prefs(notes="Please keep the old tree. I don't want a new tree.")) and not trees.asked(prefs())


def test_a_plan_with_a_tree_and_no_room_is_asked_for_once_more(monkeypatch):
    asked, answers = [], [json.loads(json.dumps(REDBUD)), json.loads(json.dumps(LOW))]
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: (asked.append(question), answers.pop(0))[1])
    p = options.validate_prefs({"style": "california_native", "area": "front", "sqft": 470, "lawn": "replace_part", "change": "balanced",
                                "budget": "5k_15k", "sun": "full_sun", "colors": "no_pref", "maintenance": "low"}, [])
    match = {"label": "Back yard", "plants": ["Western redbud", "Deer grass"]}
    plan = worker.plan_design(b"p", p, estimate.compute(p), "", match=match, yard=STUCCO)
    assert len(asked) == 2 and "Your last plan had a new tree" in asked[1] and "Your last plan" not in asked[0]
    assert "redbud" not in asked[0] and "dry creek bed" in asked[0]                    # the style's own idea was a redbud
    assert plan["picture"] == LOW["picture"]
    assert worker.NO_NEW_TREE in worker.gemini_instruction(prefs(), plan)
    assert "tree_rule" not in worker.public_plan(plan, p)


def test_a_planner_that_insists_loses_the_tree_but_not_the_rest(monkeypatch):
    monkeypatch.setattr(worker, "make_plan", lambda *a, **k: json.loads(json.dumps(REDBUD)))
    plan = worker.plan_design(b"p", prefs(), {}, "", yard=STUCCO)
    assert "redbud" not in json.dumps(plan) and [x["name"] for x in plan["plants"]] == ["Deer grass", "California fuchsia"]
    assert "6 deer grass" in plan["zones"][0]["design"] and "mature shade tree" in plan["picture"] and "green rectangle" in plan["picture"]
    # Asked for by the homeowner, or with room for it: it stays.
    assert "redbud" in json.dumps(worker.plan_design(b"p", prefs(features=["shade_tree"]), {}, "", yard=STUCCO))
    room = worker.plan_design(b"p", prefs(), {}, "", yard={**STUCCO, "plants": STUCCO["plants"][:1], "garage": [], "door": []})
    assert "redbud" in room["picture"] and "only between 5% and 32%" in worker.gemini_instruction(prefs(), room)
    assert "tree_rule" not in worker.plan_design(b"p", prefs(), {}, "")


def test_a_failed_second_plan_still_gives_a_design(monkeypatch):
    def once(*a, again="", **k):
        if again:
            raise ValueError("cut off")
        return json.loads(json.dumps(REDBUD))
    monkeypatch.setattr(worker, "make_plan", once)
    assert "redbud" not in json.dumps(worker.plan_design(b"p", prefs(), {}, "", yard=STUCCO))


def with_a_tree(base, left, right, bottom=258):
    """New planting, and a pink crown in front of part of the bush. Its foot still shows."""
    out = planted(base)
    _noise(ImageDraw.Draw(out), (left, 150, right, bottom), (190, 120, 150), 34, 35, step=6)
    return out


def test_a_tree_before_the_kept_bush_is_measured_and_low_plants_are_not():
    base = garage_scene()

    def look(picture):
        f = compose.fidelity(base, jpeg(picture), YARD, FIT, kept=[BUSH])
        return f["gone"], f["hidden"], f["half_hidden"]
    assert look(planted(base)) == ([], [], [])
    assert look(with_a_tree(base, 390, 510)) == ([], [BUSH["label"]], [])
    low = planted(base)
    _noise(ImageDraw.Draw(low), (390, 262, 510, 300), (190, 120, 150), 34, 36, step=6)
    assert look(low) == ([], [], [])


def test_half_hidden_counts_only_when_the_reviewer_saw_it_too():
    facts = {"half_hidden": [BUSH["label"]], "covered": 0.0, "edges": 0.97, "street": True}
    assert worker.passed(worker.measured({**GOOD, "hidden_plants": []}, facts, []))
    r = worker.measured({**GOOD, "hidden_plants": ["Large bush near the garage corner"]}, facts, [])
    assert not worker.passed(r) and r["hidden"] == [BUSH["label"]] and worker.failed_checks(r) == ["kept_items_present"]
    # The reviewer alone isn't enough, and what was measured clearly needs no reviewer.
    assert worker.passed(worker.measured({**GOOD, "hidden_plants": [BUSH["label"]]}, {**facts, "half_hidden": []}, []))
    assert not worker.passed(worker.measured(GOOD, {**facts, "hidden": [BUSH["label"]]}, []))


def test_the_tree_before_the_bush_is_taken_out_in_the_second_drawing(monkeypatch):
    base = garage_scene()
    sent, asked, pictures = [], [], [with_a_tree(base, 390, 510), planted(base)]
    monkeypatch.setattr(gemini, "edit_image", lambda photo, text, **k: (sent.append(text), (jpeg(pictures.pop(0)), "image/jpeg"))[1])
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: (asked.append(question), {**GOOD, "added_objects": []})[1])
    _image, quality = worker.render_with_review(align.to_jpeg(base), prefs(), SEEN, base=base, yard=GARAGE_YARD,
                                                plants={"keep": [BUSH["label"]]})
    assert '"hidden_plants"' in asked[0] and BUSH["label"] in asked[0]
    assert quality["passed"] and quality["renders"] == 2 and quality["settings"] == "gemini (touch-up)" and "hidden" not in quality
    assert BUSH["label"] in sent[1] and "trunk and branches" in sent[1]
    r = {**GOOD, "kept_items_present": False, "hidden": [BUSH["label"]]}
    own = worker.touch_up_instruction(r, prefs(features=["shade_tree"]))
    assert "move it well to the side" in own and "trunk and branches" not in own
    assert BUSH["label"] in worker.retry_emphasis({**r, "house_preserved": False}, prefs())


def test_a_plan_never_trims_a_plant_that_stays():
    said = "Trim the mature shrub neatly, add 3 Pacific Mist manzanita in front, in bark mulch. Clipped Westringia lines the walk."
    plan = worker.clean_plan({**LOW, "zones": [{"where": "garage bed", "design": said}],
                              "picture": "The neatly trimmed existing bush stands by the garage. Prune the large shrub. Sage fills the bed."},
                             prefs(), STUCCO)
    assert plan["zones"][0]["design"] == "Add 3 Pacific Mist manzanita in front, in bark mulch. Clipped Westringia lines the walk."
    assert plan["picture"] == "The existing bush stands by the garage. Sage fills the bed."
    assert worker.untrimmed("6 sage with steel edging and trim. Low plants.") == "6 sage with steel edging and trim. Low plants."
    assert "Never plan to trim" in worker.yard_block(STUCCO)
    assert "trimming is fine" not in worker.gemini_instruction(prefs(), SEEN, plants={"keep": [BUSH["label"]]})


def test_the_drawing_that_keeps_the_bush_wins():
    # The second v26.7 stucco test: the first drawing lost the bush, the second had it but looked less real.
    lost = {**GOOD, "kept_items_present": False, "entry_clear": False}
    assert worker.score({**GOOD, "realistic": False}) > worker.score(lost)


def test_the_reviewer_knows_about_the_path_that_was_asked_for(monkeypatch):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: (asked.append(question), dict(GOOD))[1])
    worker.review(b"a", b"b", prefs(features=["path_walkway"]), {"new_path": "a 4 ft wide path of tan decomposed granite"})
    worker.review(b"a", b"b", prefs(), {})
    assert "meant to be there: a 4 ft wide path of tan decomposed granite" in asked[0] and "meant to be there" not in asked[1]


def test_the_path_that_was_asked_for_survives_the_second_drawing(monkeypatch):
    # The fourth v26.7 stucco test: a good first drawing, and a second one that took the path out.
    p = prefs(features=["path_walkway"])
    answers = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: (answers.append(question), {
        **GOOD, "added_objects": ["decomposed granite path from the sidewalk to the porch"], "new_path_seen": "tan path to the porch"})[1])
    r = worker.review(b"a", b"b", p, {"new_path": GRANITE})
    assert worker.passed(worker.measured(r, {}, []))
    bad = {**GOOD, "added_objects": True, "added_names": ["wooden bench"],
           "issues": "The decomposed granite path is hardscape, not native. A wooden bench stands by the door."}
    text = worker.touch_up_instruction(bad, p)
    assert "is hardscape" not in text and "A wooden bench stands by the door" in text and "was asked for: keep it" in text
    assert "is hardscape" not in worker.retry_emphasis(bad, p) and "keep it, all of it" not in worker.touch_up_instruction(bad, prefs())


def test_a_picture_without_the_path_that_was_asked_for_fails():
    p = prefs(features=["path_walkway"])
    r = worker.measured({**GOOD, "new_path_seen": ""}, {}, [])
    assert worker.failed_checks(r) == ["path_missing"] and worker.can_touch_up(r) and worker.score(r) < worker.score(GOOD)
    assert "is missing" in worker.touch_up_instruction(r, p) and "left out the new path" in worker.retry_emphasis(r, p)
    assert "leaves out the new path" in worker.friendly_note(r)
    assert worker.passed(worker.measured(GOOD, {}, []))                 # not asked for: nothing to miss
