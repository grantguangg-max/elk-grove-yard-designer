"""Ballpark cost range. Deterministic code, not the AI model.

PLACEHOLDER RATES: rough Greater Sacramento installed-cost guesses for planning
only. Replace them with numbers from your landscaper interviews before showing
estimates to real homeowners. Every number lives here so one file changes when
the rates do.
"""
from options import BUDGETS, CHANGE, lawn_line, small_yard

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
    "seat_walls": (2000, 6000),       # about 25 ft in all, 1.5 ft high; both from published prices, December 2026 (ADR-0044)
    "fountain": (1500, 5000),
    "synthetic_turf": (2000, 6000),
    "drip_irrigation": (1000, 3000),
}

# Lawn removal (sod removal, haul-away, soil prep), per sq ft of the yard,
# assuming the lawn covers about this share of it.
LAWN_REMOVAL_RATE = (1.5, 3.5)
LAWN_SHARE = {"replace_all": 0.6, "replace_part": 0.3, "keep": 0.0, "no_lawn": 0.0}

# How much of the yard the lawn is taken to cover. v26.6: the part that stays isn't planted, so it isn't priced.
LAWN_COVER = 0.6

CHANGE_WORDS = {"refresh": "a refresh", "balanced": "a balanced change", "makeover": "a full makeover"}

MINIMUM_JOB = (3000, 5000)
ROUND_TO = 500


# Side yards and parkway strips cost less per square foot: simpler planting, mostly
# gravel and paths (ADR-0020).
AREA_FACTOR = {"left": 0.75, "right": 0.75, "strip": 0.85}


def budget_fit(low, high, budget):
    """How a ballpark compares with the budget's ceiling (v24.1, the launch plan's release test):
    "within"  the whole range fits;
    "partial" the low end is under the ceiling: show the part that fits ($low to the ceiling);
    "edge"    the low end equals the ceiling: only the lowest estimate fits;
    "over"    the low end is above it: show the minimum gap.
    Anything but "within" runs past the budget, so the plan suggests a first phase."""
    budget_max = BUDGETS.get(budget, {}).get("max")
    if budget_max is None:
        return {"over_budget": False, "budget_status": "", "budget_max": None, "budget_gap_min": 0, "budget_gap_max": 0}
    if high <= budget_max:
        status = "within"
    elif low < budget_max:
        status = "partial"
    elif low == budget_max:
        status = "edge"
    else:
        status = "over"
    return {"over_budget": status != "within", "budget_status": status, "budget_max": budget_max,
            "budget_gap_min": _round(max(0, low - budget_max)), "budget_gap_max": _round(max(0, high - budget_max))}


SMALL_WALL = (700, 2000)       # one of about 8 ft in a small yard, at the same price a foot (ADR-0063)


def adder(item, small):
    """What a feature adds. small: a small yard, which gets one short wall."""
    return SMALL_WALL if small and item == "seat_walls" else FEATURE_ADDERS.get(item, (0, 0))


def planted_sqft(prefs):
    """The part of the yard that gets new planting and materials: all of it, less the lawn that stays."""
    stays = LAWN_COVER - LAWN_SHARE.get(prefs.get("lawn"), 0) if lawn_line(prefs) else 0
    return int(round(int(prefs["sqft"]) * (1 - stays)))


def _factor(prefs, measured):
    """Measured beds are all planted, so a lighter change doesn't make them cheaper: what stays was left out with the tape."""
    return (1 if measured else CHANGE[prefs["change"]]["cost_factor"]) * AREA_FACTOR.get(prefs.get("area"), 1)


NOT_HOME_NOTE = "A rough guess: our prices are for home yards, and this photo doesn't look like one. "


HIGHLIGHT_NOTE = "It covers the area you highlighted, at the size you typed, without taking out any paving or lawn. "


def compute(prefs, beds=None, short_wall=None):
    """beds: the ground to plant as measured with a tape (ADR-0066). short_wall: what the design was priced with, whatever the tape says."""
    sqft = int(prefs["sqft"])
    planted = beds or planted_sqft(prefs)
    factor = _factor(prefs, beds)
    short_wall = small_yard(prefs) if short_wall is None else short_wall
    low_rate, high_rate = STYLE_RATES[prefs["style"]]
    low = planted * low_rate * factor
    high = planted * high_rate * factor
    for item in prefs["features"]:
        add_low, add_high = adder(item, short_wall)
        low += add_low
        high += add_high
    share = LAWN_SHARE.get(prefs["lawn"], 0)
    low += sqft * share * LAWN_REMOVAL_RATE[0]
    high += sqft * share * LAWN_REMOVAL_RATE[1]
    low = _round(max(low, MINIMUM_JOB[0]))
    high = _round(max(high, MINIMUM_JOB[1]))

    fit = budget_fit(low, high, prefs["budget"])
    return {
        "low": low,
        "high": high,
        "sqft": sqft,
        "planted_sqft": planted,
        **({"small_wall": True} if short_wall and "seat_walls" in prefs["features"] else {}),
        **({"measured": True} if beds else {}),
        "budget": BUDGETS[prefs["budget"]]["label"],
        **fit,
        "basis": f"${low_rate}-${high_rate} per sq ft for this style"
                 + (f" on the {planted:,} sq ft of beds you measured" if beds else
                    f" on about {round(planted, -1):,} sq ft (the lawn that stays isn't counted)" if planted < sqft else "")
                 + ("" if beds or CHANGE[prefs["change"]]["cost_factor"] == 1
                    else f", scaled for {CHANGE_WORDS[prefs['change']]}")
                 + (", lower for a side yard or strip" if prefs.get("area") in AREA_FACTOR else "")
                 + (", lawn removal" if share else "")
                 + (", plus your features" if prefs["features"] else ""),
        "note": (NOT_HOME_NOTE if prefs.get("not_home") else "") + (HIGHLIGHT_NOTE if prefs.get("highlighted") else "") + "Planning estimate only, not a bid. Real quotes depend on site conditions, "
                "demolition, irrigation, materials and labor.",
    }


def measured_prefs(prefs, beds):
    """The same choices for a yard of the size the tape says: the lawn's share of the yard stays what it was (ADR-0066)."""
    planted = planted_sqft(prefs)
    return {**prefs, "sqft": max(1, int(round(int(prefs["sqft"]) * beds / planted)))} if planted else prefs


def measured(prefs, beds, saved):
    """The ballpark for the beds the homeowner measured, at the same rates, with what the photo's own ballpark was."""
    out = list((saved or {}).get("features_out") or [])
    kept = {**measured_prefs(prefs, beds), "features": [f for f in prefs.get("features") or [] if f not in out]}
    short_wall = bool((saved or {}).get("small_wall")) if saved else None
    return {**compute(kept, beds, short_wall), **({"features_out": out} if out else {}), "photo_low": (saved or {}).get("low"), "photo_high": (saved or {}).get("high")}


def without(prefs, features):
    """The cost of a design whose picture never got these features (ADR-0047)."""
    return {**compute({**prefs, "features": [f for f in prefs.get("features") or [] if f not in features]}), "features_out": list(features)}


FEATURE_LABELS = {
    "patio_seating": "Patio or seating", "path_walkway": "Path or walkway", "shade_tree": "Shade tree",
    "vegetable_beds": "Vegetable beds", "lighting": "Lighting", "fire_pit": "Fire pit",
    "seat_walls": "Stone seat walls", "fountain": "Fountain",
    "synthetic_turf": "Synthetic turf", "drip_irrigation": "Drip irrigation",
}


def parts(prefs, saved=None):
    """How the range is built, for the result page. Same rates as compute().

    saved: the design's own estimate. One made before v26.6 priced the whole yard, and its parts still have to add up to it."""
    sqft = int(prefs["sqft"])
    planted = int(saved.get("planted_sqft") or sqft) if saved else planted_sqft(prefs)
    taped = bool(saved and saved.get("measured"))
    factor = _factor(prefs, taped)
    low_rate, high_rate = STYLE_RATES[prefs["style"]]
    label = "Planting, mulch and materials" + (f" ({planted:,} sq ft of beds)" if taped else f" (about {round(planted, -1):,} sq ft)" if planted < sqft else "")
    out = [{"label": label, "low": _round(planted * low_rate * factor), "high": _round(planted * high_rate * factor)}]
    share = LAWN_SHARE.get(prefs.get("lawn"), 0)
    if share:
        out.append({"label": f"Lawn removal (about {int(sqft * share):,} sq ft of grass)",
                    "low": _round(sqft * share * LAWN_REMOVAL_RATE[0]), "high": _round(sqft * share * LAWN_REMOVAL_RATE[1])})
    for item in prefs.get("features") or []:
        if item in FEATURE_ADDERS and item not in ((saved or {}).get("features_out") or []):
            # An older small design was priced with the long walls, and its parts have to add up to that.
            low, high = adder(item, saved.get("small_wall") if saved else small_yard(prefs))
            out.append({"label": FEATURE_LABELS.get(item, item.replace("_", " ").capitalize()), "low": low, "high": high})
    # A very small job costs a landscaper's minimum, and the parts add up to it. A line of its own ran from high to low ("$1,300 to $500").
    short = [max(0, least - sum(p[k] for p in out)) for k, least in zip(("low", "high"), MINIMUM_JOB)]
    if any(short):
        first = out[0]
        low, high = first["low"] + short[0], first["high"] + short[1]
        out[0] = {"label": first["label"] + ", raised to what a small job costs at least", "low": low, "high": max(low, high)}
    return out


CHANGE_ORDER = ["makeover", "balanced", "refresh"]


def fit_budget(prefs):
    """The smallest change to these choices whose ballpark low end fits the budget.

    Tries the same change level with the costliest features dropped first, then
    lighter change levels. Returns (new_prefs, changes, fits) or None when the
    design already fits or has no budget ceiling.
    """
    ceiling = BUDGETS[prefs["budget"]]["max"]
    if ceiling is None or compute(prefs)["low"] <= ceiling:
        return None
    features = sorted(prefs.get("features") or [], key=lambda f: -adder(f, small_yard(prefs))[0])
    start = CHANGE_ORDER.index(prefs["change"]) if prefs["change"] in CHANGE_ORDER else 0
    best = None
    for level in CHANGE_ORDER[start:]:
        for drop in range(len(features) + 1):
            trial = {**prefs, "change": level, "features": [f for f in prefs.get("features") or [] if f not in features[:drop]]}
            low = compute(trial)["low"]
            changes = ([f"{CHANGE[prefs['change']]['label']} to {CHANGE[level]['label'].lower()}"] if level != prefs["change"] else []) \
                + [f"Dropped {FEATURE_LABELS.get(f, f).lower()}" for f in features[:drop]]
            if low <= ceiling:
                return trial, changes, True
            if best is None or low < best[0]:
                best = (low, trial, changes)
    return best[1], best[2], False


def grass_sqft(prefs):
    """Grass this design replaces, by the same share the estimate assumes."""
    if prefs.get("not_home"):      # ADR-0070: no rebate figures from a photo that isn't a home's yard
        return 0
    return int(int(prefs["sqft"]) * LAWN_SHARE.get(prefs.get("lawn"), 0))


def _round(value):
    return int(round(value / ROUND_TO) * ROUND_TO)
