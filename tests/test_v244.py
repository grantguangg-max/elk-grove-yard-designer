"""v24.4 (ADR-0029): the image brief stops inviting tree stakes and path lights, protects the sidewalk's
width and a short walk off the driveway, and the review and retry catch all of it."""
import options
import photo_check
import worker

PREFS = {"area": "front", "style": "california_native", "lawn": "replace_all", "features": ["drip_irrigation"],
         "keep": ["Two young shade trees", "Concrete driveway"], "colors": "no_pref", "change": "makeover",
         "labels": {"area": "Front yard", "style": "California native", "features": ["Drip irrigation"]}}
GOOD = {"house_preserved": True, "garage_preserved": True, "hidden_revealed": False, "realistic": True,
        "style_match": 4, "entry_clear": True, "paving_preserved": True, "outside_preserved": True,
        "kept_items_present": True, "added_objects": False}


def brief(prefs=PREFS):
    return worker.gemini_instruction(prefs, {"zones": [{"where": "lawn", "design": "native drifts"}]})


def test_the_brief_no_longer_names_stakes_or_allows_unasked_lights():
    text = brief().lower()
    assert "path lights" not in text and text.count("stake") <= 1      # only in the list of what not to add
    assert "add no lights, furniture" in text


def test_lights_are_fine_when_asked_for():
    asked = {**PREFS, "features": ["lighting"], "labels": {**PREFS["labels"], "features": ["Outdoor lighting"]}}
    assert options.FEATURES["lighting"]["prompt"] in brief(asked)


def test_the_sidewalk_width_and_a_walk_off_the_driveway_are_protected():
    text = brief()
    assert "the full width of the public sidewalk" in text
    assert "every walk, landing and step to the front door, at their full width" in text
    assert "keep it at its current width" in options.CURB_RULE
    assert "Zones are planting areas only" in worker.DESIGN_RULES


def test_the_review_looks_for_stakes_lights_sidewalk_width_and_covered_meters():
    import ai
    seen = {}
    orig = ai.ask_json
    ai.ask_json = lambda images, system, question, **kw: seen.setdefault("q", question) and {}
    try:
        worker.review(b"x", b"y", PREFS)
    finally:
        ai.ask_json = orig
    q = seen["q"]
    assert "tree stake or tie" in q and "light or lamp" in q and "low path lights are landscaping" not in q
    assert "just as wide where it crosses the yard" in q
    assert "short walk from the driveway along the house" in q
    assert "utility meter or box in the original is still uncovered" in q


def test_one_retry_fixes_every_problem_the_review_found():
    bad = {**GOOD, "added_objects": True, "paving_preserved": False, "entry_clear": False,
           "issues": "stakes on both street trees, sidewalk narrowed, walk planted over"}
    assert not worker.passed(bad)
    emphasis = worker.retry_emphasis(bad, PREFS)
    assert "Fix all of this" in emphasis and "stakes on both street trees" in emphasis
    assert "sidewalk at its full width" in emphasis and options.ADD_ONLY_LANDSCAPING in emphasis
    assert "in the way of the front door" in emphasis
    assert emphasis.count("\n- ") == 3


def test_the_photo_check_counts_a_walk_off_the_driveway_and_offers_to_keep_it():
    assert "from the driveway along the front of the house to the door counts" in photo_check.QUESTION
    assert '"Front walk"' in photo_check.QUESTION
