"""v29.7 (ADR-0065): a walk along the house, and plans that put things on it."""
import pytest

import area
import compose
import trees
import worker
from test_v25 import GOOD

HOUSE_WALK = [[[420, 660], [800, 660], [800, 690], [420, 690]]]
TO_STREET = [[[500, 600], [540, 600], [560, 900], [480, 900]]]
LAWN = [[200, 700], [800, 700], [800, 900], [200, 900]]


def yard(walks=HOUSE_WALK, plants=()):
    return {"areas": [LAWN], "walks": walks, "walk_labels": ["front walk"], "labels": ["front lawn"], "plants": list(plants), "garage": [], "door": []}


def test_only_a_walk_from_side_to_side_counts():
    assert area.walk_across(HOUSE_WALK) == (420, 800) and area.walk_across(TO_STREET) is None is area.walk_across([])
    assert area.walk_across([[[480, 600], [520, 600], [520, 610], [480, 610]]]) is None        # a landing


def test_a_new_tree_has_no_room_on_that_walk():
    assert trees.room(yard()) == [(200, 420)] and trees.room(yard(TO_STREET)) is None
    bush = {"label": "bush", "points": [[150, 700], [250, 700], [250, 780], [150, 780]]}
    assert trees.room(yard(plants=[bush])) == []


@pytest.mark.parametrize("text,bad", [
    ("Bed between the front walk and the stone veneer", True), ("Positioned between the house and the front walk", True), ("A drift along the house wall", False),
    ("Boulders behind the walk", True), ("Bed between the front walk and the sidewalk", False), ("The strip along the house stays as it is", False),
    ("Lawn on the street side of the walk", False)])
def test_what_stands_on_the_walk(text, bad):
    assert worker.plans_on_the_walk({"zones": [{"where": text, "design": "Sage."}]}) == bad


def test_the_plan_is_asked_for_again_and_then_cleaned(monkeypatch):
    asked = []
    bad = {"is_yard": True, "zones": [{"where": "Bed between the front walk and the house", "design": "Redbud."}, {"where": "Front lawn", "design": "Sage."}],
           "picture": "A redbud stands between the front walk and the house. Sage fills the lawn.", "plants": []}
    monkeypatch.setattr(worker, "make_plan", lambda *a, again="", **k: asked.append(again) or dict(bad))
    monkeypatch.setattr(worker, "clean_plan", lambda plan, prefs, yard: plan)
    prefs = {"area": "front", "features": [], "keep": [], "notes": "", "plants": []}
    plan = worker.plan_design(b"", prefs, {}, "", yard=yard())
    assert asked == ["", worker.WALK_AGAIN] and [z["where"] for z in plan["zones"]][1:] == ["Front lawn"] and plan["picture"].endswith("Sage fills the lawn.")
    assert "street side" in plan["zones"][0]["where"] and not worker.plans_on_the_walk(plan)
    asked.clear()
    worker.plan_design(b"", prefs, {}, "", yard=yard(TO_STREET))
    assert asked == [""]


def test_one_retry_names_both_and_its_plan_is_checked_too(monkeypatch):
    bad = {"is_yard": True, "zones": [{"where": "Bed between the front walk and the house", "design": "Western redbud with sage."}, {"where": "Lawn", "design": "Stays."}],
           "picture": "A western redbud stands between the house and the front walk.", "plants": [{"name": "Western redbud"}, {"name": "John Dourley manzanita"}]}
    bush = {"label": "bush", "points": [[150, 700], [250, 700], [250, 780], [150, 780]]}
    asked, answers = [], [{**bad, "zones": [{"where": "Lawn", "design": "A western redbud."}], "picture": "A western redbud."}, bad]
    monkeypatch.setattr(worker, "make_plan", lambda *a, again="", **k: asked.append(again) or dict(answers[len(asked) - 1]))
    monkeypatch.setattr(worker, "clean_plan", lambda plan, prefs, yard: plan)
    prefs = {"area": "front", "features": [], "keep": [], "notes": "", "plants": []}
    plan = worker.plan_design(b"", prefs, {}, "", yard=yard(plants=[bush]))
    assert asked == ["", worker.NO_TREE_AGAIN] and not worker.plans_on_the_walk(plan) and not trees.planned(plan)
    assert plan["tree_rule"] == worker.NO_NEW_TREE and "street side" in plan["zones"][0]["where"]


def test_the_question_says_so():
    assert "stays as it is today" in worker.walk_line({"area": "front", "features": []}, yard())
    assert "stays as it is today" not in worker.walk_line({"area": "front", "features": []}, yard(TO_STREET))


def test_the_note_names_the_walk_when_a_good_part_is_covered():
    def note(share, **more):
        return worker.friendly_note(worker.measured({**GOOD, **more}, {"front_walk": share}, []))
    assert "walk to your front door" in note(0.52) and "walk to your front door" in note(0.4, entry_clear=False)
    assert note(0.1, entry_clear=False) == "Something may be in the way of your front door." and note(0.4) == ""
    assert compose.FRONT_WALK_LOST == 0.5


def test_places_in_percent_stay_out_of_the_text():
    assert trees.without_percents("One redbud, planted at 61% across photo from left edge, in mulch.") == "One redbud, in mulch."


def _pictures():
    """A lawn, a garden that fills it, and the same garden with nearly everything taken out."""
    import io
    from PIL import Image, ImageDraw
    def jpeg(im):
        out = io.BytesIO(); im.save(out, "JPEG", quality=95); return out.getvalue()
    base = Image.new("RGB", (1024, 768), (120, 150, 80))
    full, bare = base.copy(), base.copy()
    ImageDraw.Draw(full).rectangle((100, 450, 900, 740), fill=(120, 70, 50))
    ImageDraw.Draw(bare).rectangle((100, 450, 250, 740), fill=(120, 70, 50))
    return base, jpeg(full), jpeg(bare)


LOT = [[[98, 586], [879, 586], [879, 964], [98, 964]]]


def test_a_correction_that_empties_the_garden_is_noticed():
    base, full, bare = _pictures()
    assert compose.emptied(base, full, bare, LOT)[0] > 0.7 and compose.emptied(base, full, full, LOT)[0] == 0
    assert compose.emptied(base, full, bare, None) == (None, None)
    # Plants taken off the neighbor's ground don't count.
    assert compose.emptied(base, full, bare, LOT, [[[245, 500], [900, 500], [900, 1000], [245, 1000]]])[0] < 0.1


def test_an_emptied_picture_never_beats_the_one_it_was_made_from():
    good = {"house_preserved": True, "kept_items_present": True, "realistic": True, "style_match": 4, "issues": ""}
    first = {**good, "kept_items_present": False, "next_door_changed": True}
    second = {**good, "style_match": 2, "emptied": True}
    assert worker.score(first) > worker.score(second) and not worker.passed({**good, "emptied": True})
    assert "fewer" in worker.friendly_note({**good, "emptied": True})


def test_the_reviewers_taste_is_not_a_mistake_to_fix():
    r = {"house_preserved": True, "kept_items_present": True, "realistic": True, "style_match": 4, "next_door_changed": True,
         "issues": "The plants are more cottage garden than native California. A shrub covers the curb."}
    prefs = {"area": "front", "features": [], "keep": [], "notes": "", "plants": [], "labels": {"style": "California native"}}
    text = worker.touch_up_instruction(r, prefs)
    assert "cottage" not in text and "covers the curb" in text and "own side stays" in text and "as full as" in text
    assert "cottage" not in worker.retry_emphasis(r, prefs) and "cottage" in worker.retry_emphasis({**r, "style_match": 2}, prefs)


def test_a_garden_emptied_down_to_mulch_is_noticed_too():
    import io
    from PIL import Image, ImageDraw
    def jpeg(colour):
        im = Image.new("RGB", (1024, 768), (190, 165, 130))
        ImageDraw.Draw(im).rectangle((100, 450, 900, 740), fill=colour)
        out = io.BytesIO(); im.save(out, "JPEG", quality=95); return out.getvalue()
    dirt = Image.new("RGB", (1024, 768), (190, 165, 130))
    back, green = compose.emptied(dirt, jpeg((70, 120, 50)), jpeg((100, 65, 45)), LOT)
    assert back < 0.1 and green > 0.9
    assert compose.emptied(dirt, jpeg((70, 120, 50)), jpeg((80, 130, 60)), LOT)[1] < 0.1


def test_an_emptied_correction_is_not_shown_even_when_the_first_has_more_wrong(monkeypatch):
    from PIL import Image
    first = {**GOOD, "kept_items_present": False, "next_door_changed": True, "features_missing": ["fountain"]}
    answers = [first, dict(GOOD), {**first, "house_preserved": False}]
    asked = []
    monkeypatch.setattr(worker.gemini, "edit_image", lambda *a, **k: asked.append(1) or (b"raw%d" % len(asked), "image/jpeg"))
    monkeypatch.setattr(worker.align, "match_to", lambda base, raw, **k: (raw, {"scale": 1, "dx": 0, "dy": 0, "cropped": 0, "agreement": 1, "gemini_size": (1, 1)}))
    monkeypatch.setattr(worker, "_faithful", lambda base, raw, image, fit, *a: (image, fit, {"gone": []}))
    monkeypatch.setattr(worker, "judge", lambda *a, **k: dict(answers[len(asked) - 1]))
    monkeypatch.setattr(compose, "emptied", lambda *a, **k: (0.1, 0.6))
    prefs = {"area": "front", "features": ["fountain"], "keep": [], "notes": "", "plants": [], "labels": {"style": "California native"}}
    monkeypatch.setattr(worker, "gemini_instruction", lambda *a, **k: "draw")
    monkeypatch.setattr(worker, "touch_up_instruction", lambda *a, **k: "fix")
    monkeypatch.setattr(worker, "retry_emphasis", lambda *a, **k: "again")
    image, quality = worker.render_with_review(b"", prefs, {}, base=Image.new("RGB", (64, 64)), yard={})
    assert len(asked) == 3 and image == b"raw1" and "emptied" in quality["tries"][1]["failed"]
