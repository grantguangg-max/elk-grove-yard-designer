"""v19.1: a clear way to the front door, a suggested entry walk, and honest carried-over choices."""
import json

from conftest import GOOD_CHECK, call
from test_api import new_design, sent, sign_in, upload_and_check  # noqa: F401  (sent is a fixture)
from test_worker import DESIGN_ID, design, item, run  # noqa: F401  (fixtures)

import api
import options
import photo_check
import worker


def test_photo_check_reports_the_walk_to_the_front_door():
    for value, expected in (("none", "none"), ("narrow", "narrow"), ("good", "good"), ("not_visible", None),
                            ("sideways", None)):
        assert photo_check.decide({**GOOD_CHECK, "entry_walk": value})["prefill"]["entry_walk"] == expected
    assert '"entry_walk"' in photo_check.QUESTION


def test_photo_check_answer_reaches_the_form(sent):  # noqa: F811
    sent["check"]["entry_walk"] = "none"
    cookies = sign_in(sent)
    _, checked = upload_and_check(cookies)
    assert checked["prefill"]["entry_walk"] == "none"


def test_every_brief_keeps_the_way_to_the_door_clear(design):  # noqa: F811
    prefs = item(design)["prefs"]
    prefs["features"] = []
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET prefs = :p",
                                ExpressionAttributeValues={":p": prefs})
    run()
    brief = design["calls"]["renders"][0]["instruction"]
    assert "the way to the front door stays open" in brief and "Entry walk:" not in brief
    assert "every walk, landing and step to the front door, at their full width" in brief
    assert options.ENTRY_RULE in design["calls"]["plan"]


def test_path_means_an_entry_walk_in_front_and_a_garden_path_in_back(design):  # noqa: F811
    prefs = item(design)["prefs"]
    prefs["features"] = ["path_walkway"]
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET prefs = :p",
                                ExpressionAttributeValues={":p": prefs})
    run()
    brief = design["calls"]["renders"][0]["instruction"]
    assert "Entry walk: a 4 ft wide walk from the sidewalk to the porch steps" in brief
    assert "a defined garden path" not in brief
    assert "The homeowner wants a path. Entry walk:" in design["calls"]["plan"]
    back = options.walkway_line({**prefs, "area": "back"})
    assert back.startswith("Path: a 3 to 4 ft wide path from the back door or patio")
    assert options.walkway_line({**prefs, "features": []}) == ""


def test_something_on_the_way_to_the_door_fails_and_retries():
    good = {"house_preserved": True, "garage_preserved": True, "hidden_revealed": False, "realistic": True,
            "style_match": 4, "entry_clear": True}
    blocked = {**good, "entry_clear": False, "issues": "boulders placed at the porch steps"}
    assert worker.passed(good) and not worker.passed(blocked)
    assert worker.score(good) > worker.score(blocked)
    assert worker.friendly_note(blocked) == "Something may be in the way of your front door."
    emphasis = worker.retry_emphasis(blocked, {"labels": {"style": "California native"}})
    assert "in the way of the front door" in emphasis and "boulders placed at the porch steps" in emphasis
    # Reviews from before the key existed still pass.
    assert worker.passed({k: v for k, v in good.items() if k != "entry_clear"})


def test_review_asks_about_the_front_door(design):  # noqa: F811
    run()
    assert '"entry_clear"' in design["calls"]["reviews"][0]


def test_last_choices_remember_which_yard_they_came_from(sent):  # noqa: F811
    cookies = sign_in(sent)
    assert new_design(cookies, features=["synthetic_turf", "drip_irrigation"])["statusCode"] == 200
    me = json.loads(call(api, "GET /api/me", cookies=cookies)["body"])
    assert me["last_prefs"]["from_area"] == "front" and sorted(me["last_prefs"]["features"]) == ["drip_irrigation",
                                                                                                "synthetic_turf"]
    assert "area" not in me["last_prefs"]
