"""v28.7 (ADR-0052): two faults from the first designs of the site test."""
import pytest

import plants
import worker
from test_v25 import GOOD

FRONT = {"area": "front", "features": ["path_walkway"], "keep": [], "labels": {"style": "Modern", "area": "Front yard"}}
DRAWN = ["flagstone walk from the sidewalk to the porch"]


@pytest.mark.parametrize("prefs,seen,fails", [
    (FRONT, {"old_walk": "changed", "new_paths": DRAWN}, False),                                # asked for, drawn, and in the cost
    (FRONT, {"old_walk": "gone", "new_paths": DRAWN}, False),
    (FRONT, {"old_walk": "changed", "new_paths": []}, True),                                    # changed, and no new one to show for it
    ({**FRONT, "walk_there": True}, {"old_walk": "changed", "new_paths": DRAWN}, True),         # a whole walk stays (v28)
    ({**FRONT, "features": []}, {"old_walk": "changed", "new_paths": DRAWN}, True),             # nobody asked, and it isn't in the cost
])
def test_a_walk_that_was_asked_for_may_replace_the_old_one(prefs, seen, fails):
    assert bool(worker.with_look(GOOD, seen, prefs).get("walk_replaced")) is fails


@pytest.mark.parametrize("name,rating", [
    ("Lomandra 'Breeze'", "M"), ("Lomandra 'Breeze' (Dwarf Mat Rush)", "M"), ("Lomandra 'Katrinus Deluxe'", "LO"),
    ("Lomandra 'Lime Tuff'", None), ("Abelia 'Kaleidoscope'", "M"), ("Salvia 'May Night'", "M"),                # mixed kinds are looked up by name
    ("Red yucca (Hesperaloe parviflora)", "LO"), ("Lavender 'Provence'", "LO"), ("Catmint 'Walker's Low'", "LO"),
    ("Coneflower 'Magnus'", "M"), ("Something nobody lists", None), ("", None), (None, None)])
def test_a_plant_is_rated_the_way_the_planner_writes_it(name, rating):
    assert plants.rating(name) == rating


def test_the_card_shows_the_checked_rating_not_the_planners_guess():
    assert worker.checked_water("Lomandra 'Breeze'", "very low") == ("moderate", True)
    assert worker.checked_water("Lomandra 'Lime Tuff'", "very low") == ("very low", False)
