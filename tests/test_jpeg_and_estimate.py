import io

import pytest
from conftest import PREFS, make_jpeg
from PIL import Image

import estimate
import photo_check
from jpeg_tools import BadImage, clean_jpeg
from options import InvalidPrefs, describe, validate_prefs


def test_clean_removes_exif_and_gps_and_reads_size():
    raw = make_jpeg(800, 600, gps=True)
    assert b"Exif" in raw and b"PhoneMaker" in raw
    clean, width, height = clean_jpeg(raw)
    assert (width, height) == (800, 600)
    assert b"Exif" not in clean and b"PhoneMaker" not in clean
    assert Image.open(io.BytesIO(clean)).size == (800, 600)


@pytest.mark.parametrize("data", [b"", b"GIF89a....", b"\xff\xd8\xff\xe1\x00"])
def test_clean_rejects_non_jpeg(data):
    with pytest.raises(BadImage):
        clean_jpeg(data)


def test_photo_rules_reject_small_and_panorama():
    with pytest.raises(photo_check.PhotoRejected):
        photo_check.clean(make_jpeg(300, 200))
    with pytest.raises(photo_check.PhotoRejected):
        photo_check.clean(make_jpeg(2000, 600))


def prefs(**change):
    return validate_prefs({**PREFS, **change}, ["Large oak tree", "Brick walkway"])


def test_validate_prefs_and_labels():
    p = prefs()
    assert p["labels"]["budget"] == "$5,000-$15,000"
    assert p["sqft_source"] == "estimate"
    assert "Keep as is: Large oak tree" in describe(p)


@pytest.mark.parametrize("field, value", [
    ("style", "jungle"), ("budget", "lots"), ("uses", ["moat"]), ("sqft", 10),
    ("keep", ["Something the AI never saw"]), ("change", "extreme"),
])
def test_invalid_prefs(field, value):
    with pytest.raises(InvalidPrefs):
        prefs(**{field: value})


def test_defaults_for_optional_fields():
    p = validate_prefs({"area": "back", "sqft": 400, "style": "family_lawn_lite"})
    assert (p["budget"], p["sun"], p["change"], p["lawn"]) == ("not_sure", "not_sure", "balanced", "no_lawn")


def test_estimate_style_lawn_and_features():
    p = prefs(change="makeover", features=["path_walkway"], lawn="replace_all")
    result = estimate.compute(p)
    # low: 600*10 + 1200 + 600*0.6*1.5 = 7740 -> 7500 ; high: 600*22 + 4000 + 600*0.6*3.5 = 18460 -> 18500
    assert (result["low"], result["high"]) == (7500, 18500)
    # v24.1: only $7,500-$15,000 of it fits a $5,000-$15,000 budget, so the plan suggests a first phase.
    assert result["budget_status"] == "partial" and result["over_budget"] is True


def test_estimate_flags_over_budget_and_refresh_costs_less():
    full = estimate.compute(prefs(change="makeover", budget="under_5k"))
    refresh = estimate.compute(prefs(change="refresh", budget="under_5k"))
    assert full["over_budget"] is True
    assert refresh["low"] < full["low"]


def test_photo_check_rules():
    from conftest import GOOD_CHECK
    assert photo_check.decide(GOOD_CHECK)["verdict"] == "ok"
    assert photo_check.decide({**GOOD_CHECK, "is_yard": False, "reason_if_not": "It's a kitchen."})["verdict"] == "reject"
    assert photo_check.decide({**GOOD_CHECK, "yard_fraction": 0.1})["verdict"] == "reject"
    warn = photo_check.decide({**GOOD_CHECK, "lighting": "dim", "license_plate_visible": True, "people_visible": True})
    assert warn["verdict"] == "warn" and warn["privacy"] == ["people", "license_plate"] and warn["warnings"]
    assert warn["prefill"]["sqft_low"] == 500 and warn["prefill"]["keep_candidates"][0] == "Large oak tree"
    silly = photo_check.decide({**GOOD_CHECK, "sqft_low": 900, "sqft_high": 100})
    assert silly["prefill"]["sqft_low"] == 0  # nonsense ranges are dropped, not shown
