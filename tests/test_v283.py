"""v28.3 (ADR-0047): what was asked for and isn't in the picture is drawn again, and never priced."""
import pytest

import align
import estimate
import gemini
import options
import worker
from test_paving import jpeg
from test_worker import design, item, run  # noqa: F401
from test_v25 import GOOD
from test_v26 import garage_scene, planted, prefs

THINGS = {"fire pit": "", "patio or sitting area": "", "chairs, bench or table": "", "raised wooden beds": ""}
ASKED = ["drip_irrigation", "fire_pit", "lighting", "patio_seating"]


def wants(features, **extra):
    return {"avoid": [], "uses": [], **prefs(**extra), "features": features}


@pytest.mark.parametrize("things,missing", [
    (THINGS, ["fire_pit", "patio_seating"]),
    ({**THINGS, "fire pit": "right bed by the driveway"}, ["patio_seating"]),
    ({**THINGS, "fire pit": "right bed", "chairs, bench or table": "around the fire pit"}, []),   # chairs are somewhere to sit
    ({}, []), (None, []), ({"fire pit": "none"}, ["fire_pit"])])                                 # no answer is no reason to fail
def test_what_the_picture_lacks_is_named(things, missing):
    assert worker.features_missing({"things": things}, wants(ASKED)) == missing
    assert worker.features_missing({"things": things}, wants(["lighting", "drip_irrigation"])) == []


def test_the_open_question_does_not_tell_what_was_asked_for(monkeypatch):
    asked = []
    monkeypatch.setattr(worker.ai, "ask_json", lambda images, system, question, **k: (asked.append(question), {})[1])
    worker.look(b"a", b"b", wants(["fire_pit"]), {})
    worker.look(b"a", b"b", wants(["patio_seating"]), {})
    worker.look(b"a", b"b", wants(["lighting"]), {})
    assert asked[0] == asked[1] and '"fire pit", "patio or sitting area"' in asked[0] and '"things"' not in asked[2]


def test_a_missing_feature_fails_and_is_added_in_the_next_drawing():
    p = wants(ASKED)
    r = worker.with_look(GOOD, {"things": THINGS}, p)
    assert worker.broken_rules(r) == ["features_missing"] and not worker.passed(r) and worker.can_touch_up(r)
    for text in (worker.touch_up_instruction(r, p), worker.retry_emphasis(r, p)):
        assert options.FEATURES["fire_pit"]["prompt"] in text and options.FEATURES["patio_seating"]["prompt"] in text
    assert worker.friendly_note(r) == ("The picture leaves out the fire pit and patio or seating you asked for, "
                                       "so the cost and the plan do too.")


def test_after_the_last_drawing_it_is_reported(monkeypatch):
    base, p = garage_scene(), wants(ASKED)
    calls = []
    monkeypatch.setattr(gemini, "edit_image", lambda *a, **k: (calls.append(a), (jpeg(planted(base)), "image/jpeg"))[1])
    monkeypatch.setattr(worker, "review", lambda *a, **k: dict(GOOD))
    monkeypatch.setattr(worker, "look", lambda *a, **k: {"things": THINGS})
    _image, quality = worker.render_with_review(align.to_jpeg(base), p, {}, base=base)
    assert len(calls) == worker.MAX_RENDERS and quality["features_missing"] == ["fire_pit", "patio_seating"] and not quality["passed"]


def test_the_cost_leaves_out_what_the_picture_leaves_out():
    p = {"sqft": 800, "change": "balanced", "style": "pollinator_cottage", "lawn": "no_lawn", "budget": "over_30k", "area": "front", "features": ASKED}
    full, less = estimate.compute(p), estimate.without(p, ["fire_pit", "patio_seating"])
    assert (full["low"] - less["low"], full["high"] - less["high"]) == (4000, 13000)
    labels = [x["label"] for x in estimate.parts(p, less)]
    assert "Drip irrigation" in labels and not {"Fire pit", "Patio or seating"} & set(labels)
    assert {"Fire pit", "Patio or seating"} <= {x["label"] for x in estimate.parts(p, full)}


def test_the_plan_says_what_the_picture_leaves_out():
    plan = {"design_summary": "A cottage garden.", "materials": ["Bark mulch", "Flagstone for a small patio beside the fire pit"],
            "zones": [{"where": "right bed", "design": "5 Russian sage; small patio with a fire pit."}, {"where": "left bed", "design": "Lavender."}]}
    out = options.without_features(plan, ["fire_pit", "patio_seating"])
    assert out["materials"] == ["Bark mulch"] and out["zones"][1] == plan["zones"][1]
    assert out["zones"][0]["design"].startswith("The picture shows this area without the fire pit and patio or seating. 5 Russian")
    assert out["design_summary"].startswith("The picture and the cost leave out the fire pit and patio or seating. A cottage")
    assert options.without_features(plan, []) is plan


def test_a_finished_design_is_saved_without_them(design, monkeypatch):  # noqa: F811
    table = worker.table()
    key = {"pk": item(design)["pk"]}
    before = item(design)["prefs"]
    table.update_item(Key=key, UpdateExpression="SET prefs.features = :f", ExpressionAttributeValues={":f": ASKED})
    monkeypatch.setattr(worker, "look", lambda *a, **k: {"things": THINGS})
    run()
    done = item(design)
    assert done["status"] == "done" and before["style"] == done["prefs"]["style"]
    assert done["estimate"]["features_out"] == ["fire_pit", "patio_seating"] and done["quality"]["features_missing"] == ["fire_pit", "patio_seating"]
    assert int(done["estimate"]["low"]) == estimate.compute(done["prefs"])["low"] - 4000
    assert done["analysis"]["design_summary"].startswith("The picture and the cost leave out the fire pit")
