"""Ballpark cost range. Deterministic code, not the AI model.

PLACEHOLDER RATES: rough Greater Sacramento installed-cost guesses for planning
only. Replace them with numbers from your landscaper interviews before showing
estimates to real homeowners. Every number lives here so one file changes when
the rates do.
"""
from options import BUDGETS, CHANGE

# Installed cost per square foot (low, high) for a full makeover in each style.
STYLE_RATES = {
    "california_native": (12, 25),
    "modern_low_maintenance": (15, 35),
    "pollinator_cottage": (10, 22),
    "family_lawn_lite": (9, 20),
}

# Fixed add-ons (low, high) for each feature.
FEATURE_ADDERS = {
    "patio_seating": (2500, 8000),
    "path_walkway": (1200, 4000),
    "shade_tree": (400, 1200),
    "vegetable_beds": (800, 2500),
    "lighting": (1500, 4000),
    "fire_pit": (1500, 5000),
    "synthetic_turf": (2000, 6000),
    "drip_irrigation": (1000, 3000),
}

# Lawn removal (sod removal, haul-away, soil prep), per sq ft of the yard,
# assuming the lawn covers about this share of it.
LAWN_REMOVAL_RATE = (1.5, 3.5)
LAWN_SHARE = {"replace_all": 0.6, "replace_part": 0.3, "keep": 0.0, "no_lawn": 0.0}

MINIMUM_JOB = (3000, 5000)
ROUND_TO = 500


def compute(prefs):
    sqft = int(prefs["sqft"])
    factor = CHANGE[prefs["change"]]["cost_factor"]
    low_rate, high_rate = STYLE_RATES[prefs["style"]]
    low = sqft * low_rate * factor
    high = sqft * high_rate * factor
    for item in prefs["features"]:
        add_low, add_high = FEATURE_ADDERS.get(item, (0, 0))
        low += add_low
        high += add_high
    share = LAWN_SHARE.get(prefs["lawn"], 0)
    low += sqft * share * LAWN_REMOVAL_RATE[0]
    high += sqft * share * LAWN_REMOVAL_RATE[1]
    low = _round(max(low, MINIMUM_JOB[0]))
    high = _round(max(high, MINIMUM_JOB[1]))

    budget_max = BUDGETS[prefs["budget"]]["max"]
    over_budget = budget_max is not None and low > budget_max
    return {
        "low": low,
        "high": high,
        "sqft": sqft,
        "budget": BUDGETS[prefs["budget"]]["label"],
        "over_budget": over_budget,
        "basis": f"${low_rate}-${high_rate} per sq ft for this style"
                 + ("" if factor == 1 else f", scaled for a {CHANGE[prefs['change']]['label'].lower()}")
                 + (", lawn removal" if share else "")
                 + (", plus your features" if prefs["features"] else ""),
        "note": "Planning estimate only, not a bid. Real quotes depend on site conditions, "
                "demolition, irrigation, materials and labor.",
    }


FEATURE_LABELS = {
    "patio_seating": "Patio or seating", "path_walkway": "Path or walkway", "shade_tree": "Shade tree",
    "vegetable_beds": "Vegetable beds", "lighting": "Lighting", "fire_pit": "Fire pit",
    "synthetic_turf": "Synthetic turf", "drip_irrigation": "Drip irrigation",
}


def parts(prefs):
    """How the range is built, for the result page. Same rates as compute()."""
    sqft = int(prefs["sqft"])
    factor = CHANGE[prefs["change"]]["cost_factor"]
    low_rate, high_rate = STYLE_RATES[prefs["style"]]
    out = [{"label": "Planting, mulch and materials", "low": _round(sqft * low_rate * factor),
            "high": _round(sqft * high_rate * factor)}]
    share = LAWN_SHARE.get(prefs.get("lawn"), 0)
    if share:
        out.append({"label": f"Lawn removal (about {int(sqft * share):,} sq ft of grass)",
                    "low": _round(sqft * share * LAWN_REMOVAL_RATE[0]), "high": _round(sqft * share * LAWN_REMOVAL_RATE[1])})
    for item in prefs.get("features") or []:
        if item in FEATURE_ADDERS:
            out.append({"label": FEATURE_LABELS.get(item, item.replace("_", " ").capitalize()),
                        "low": FEATURE_ADDERS[item][0], "high": FEATURE_ADDERS[item][1]})
    return out


def grass_sqft(prefs):
    """Grass this design replaces, by the same share the estimate assumes."""
    return int(int(prefs["sqft"]) * LAWN_SHARE.get(prefs.get("lawn"), 0))


def _round(value):
    return int(round(value / ROUND_TO) * ROUND_TO)
