"""Build web/examples/demo.json: the interactive demo's content (ADR-0027).

The demo (web/demo.html) walks a visitor through a design of the sample yard with
no model calls: the before and after images are the home page examples (real
YardViz designs of samples/sample-yard.jpg), the photo-check facts come from
samples/sample-yard.json, and the ballparks come from the same estimate the site
uses. Run it again whenever the examples or the sample photo change:

    python scripts/make_demo.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))

import estimate  # noqa: E402
import plants  # noqa: E402
from options import STYLES  # noqa: E402

WATER = {"VL": "very low", "LO": "low", "M": "moderate", "H": "high"}

# Plants that suit each style (from its palette), with a short reason. Each name must
# be in the checked plant list, so its water use comes from WUCOLS like a real design.
PLANTS = {
    "california_native": [
        ("Cleveland sage", "Fragrant purple flowers in spring, silver leaves all year"),
        ("Deer grass", "Fine fountains of grass that move in the wind"),
        ("California fuchsia", "Orange-red flowers for hummingbirds in late summer"),
        ("Western redbud", "A small focal tree with magenta spring blooms"),
        ("California poppy", "Bright orange spring color that reseeds itself"),
    ],
    "modern_low_maintenance": [
        ("Blue Glow agave", "A sculptural accent that almost never needs water"),
        ("Red yucca", "Tall coral flower spikes over neat grassy clumps"),
        ("Coast rosemary", "A soft gray shrub that clips into clean shapes"),
        ("Blue fescue", "Tidy blue tufts for crisp, repeating rows"),
    ],
    "pollinator_cottage": [
        ("Grosso lavender", "Purple summer spikes that bees love"),
        ("Walker's Low catmint", "Long-blooming lavender-blue mounds"),
        ("Russian sage", "Airy blue haze from summer into fall"),
        ("Moonshine yarrow", "Flat yellow flower heads for butterflies"),
        ("Hot Lips sage", "Red-and-white flowers spring to frost"),
    ],
    "family_lawn_lite": [
        ("Crape myrtle", "Summer flowers and light shade for the play lawn"),
        ("Dymondia", "A walkable silver groundcover between stepping stones"),
        ("Coast rosemary", "A tough, soft border that kids can brush past"),
        ("Coreopsis", "Cheerful yellow flowers through summer"),
    ],
}

SUMMARIES = {
    "california_native": "Native shrubs, grasses and wildflowers in drifts, with natural boulders: very low water and "
                         "spring color.",
    "modern_low_maintenance": "Clean lines, gravel and a few sculptural plants repeated in rows: almost no upkeep.",
    "pollinator_cottage": "Lavender, catmint and salvia in soft, flowering drifts for bees and butterflies, spring to "
                          "fall.",
    "family_lawn_lite": "A small, neat lawn for play, with water-wise borders and a tree for shade.",
}


# The "Under $5k" pictures (ADR-0040, scripts/make_budget_examples.py): a smaller area, refreshed, without a new walk.
LIGHT = {"sqft": 230, "change": "refresh", "lawn": "no_lawn", "features": [], "budget": "under_5k"}
# The California native picture shows more new planting than the others: about 270 sq ft, measured roughly from the photo.
LIGHT_SQFT = {"california_native": 270}


def light_choices(style):
    return {**LIGHT, "sqft": LIGHT_SQFT.get(style, LIGHT["sqft"])}


# The $5,000-$15,000 pictures (ADR-0042): new low planting and a simple walk. The two shrubs by the porch stay, so it's less than
# the whole yard. Modern costs more per square foot, so its planting is simpler.
MID = {"sqft": 500, "change": "balanced", "lawn": "no_lawn", "features": ["path_walkway"], "budget": "5k_15k"}


def mid_choices(style):
    return {**MID, "change": "refresh"} if style == "modern_low_maintenance" else MID


# The $15,000-$30,000 pictures (ADR-0041): a full makeover with a walk, lighting and a seating patio. Modern costs more per
# square foot, so there the patio would go past $30,000: it gets irrigation instead.
BIG = {"sqft": 550, "change": "makeover", "lawn": "no_lawn", "budget": "15k_30k"}
BIG_FEATURES = {key: ["path_walkway", "patio_seating", "lighting"] for key in STYLES} \
    | {"modern_low_maintenance": ["path_walkway", "lighting", "drip_irrigation"]}


LIGHT_PLANTS = {        # what the pictures show, from their own plans
    "california_native": [
        ("Cleveland sage", "Fragrant purple flowers in spring, silver leaves all year"),
        ("Deer grass", "Fine fountains of grass that move in the wind"),
        ("California fuchsia", "Orange-red flowers for hummingbirds in late summer"),
        ("Pacific Mist manzanita", "A low, gray-green carpet for the strip by the curb"),
        ("California poppy", "Bright orange spring color that reseeds itself"),
    ],
    "modern_low_maintenance": [
        ("Parry's agave", "Three blue-gray rosettes as the one accent"),
        ("Red yucca", "Tall coral flower spikes over neat grassy clumps"),
        ("Coast rosemary", "Soft, rounded shrubs along the front of the bed"),
        ("Blue grama", "Fine tufts of grass for the strip by the curb"),
    ],
    "pollinator_cottage": [
        ("Walker's Low catmint", "Long-blooming lavender-blue mounds along the curb"),
        ("May Night salvia", "Deep purple spikes that bees love"),
        ("Blanket flower", "Red and gold flowers all summer"),
    ],
    "family_lawn_lite": [
        ("Dymondia", "A walkable groundcover that fills in the strip by the curb"),
        ("Coreopsis", "Cheerful yellow flowers through summer"),
        ("Coast rosemary", "A tough, soft border that kids can brush past"),
    ],
}

LIGHT_SUMMARIES = {
    "california_native": "Sage, fuchsia and poppies in fresh mulch, in front of the shrubs that are already there.",
    "modern_low_maintenance": "A few repeated plants in dark mulch, with agaves as the one accent.",
    "pollinator_cottage": "Two drifts of flowers for bees and butterflies, in front of the shrubs that are already there.",
    "family_lawn_lite": "A flowering front bed, and a walkable groundcover filling in around the plants by the curb.",
}


BIG_PLANTS = {
    "california_native": [
        ("Cleveland sage", "Fragrant purple flowers in spring, silver leaves all year"),
        ("Pacific Mist manzanita", "A low, gray-green carpet beside the walk"),
        ("Deer grass", "Fine fountains of grass that move in the wind"),
        ("California fuchsia", "Orange-red flowers for hummingbirds in late summer"),
        ("California poppy", "Bright orange spring color that reseeds itself"),
    ],
    "modern_low_maintenance": [
        ("Blue Glow agave", "A cluster of sculptural accents by the porch"),
        ("Red yucca", "Tall coral flower spikes over neat grassy clumps"),
        ("Coast rosemary", "A row of soft gray shrubs behind the grasses"),
        ("Breeze dwarf mat rush", "Tidy green tufts, repeated by the walk and the curb"),
    ],
    "pollinator_cottage": [
        ("Grosso lavender", "Purple summer spikes that bees love"),
        ("May Night salvia", "Deep purple spikes along the curb"),
        ("Blanket flower", "Red and gold flowers all summer"),
        ("Moonshine yarrow", "Flat yellow flower heads for butterflies"),
        ("Russian sage", "Airy blue haze behind the chairs"),
    ],
    "family_lawn_lite": [
        ("Coreopsis", "Cheerful yellow flowers beside the walk"),
        ("Walker's Low catmint", "Long-blooming lavender-blue mounds along the curb"),
        ("Dymondia", "A walkable silver groundcover beside the path"),
        ("Moonshine yarrow", "Flat yellow flower heads around the patio"),
    ],
}

BIG_SUMMARIES = {
    "california_native": "A walk through sage and poppies to the porch, and two chairs on a small stone patio.",
    "modern_low_maintenance": "A paver walk with low lights, agaves and boulders on one side and rows of grasses on the other.",
    "pollinator_cottage": "Lavender by the walk, flowers around a small paver patio, and a full border along the curb.",
    "family_lawn_lite": "A place to sit out front, an easy walk to the door, and soft, low plants all around.",
}


def listed(names, key):
    out = []
    for name, why in names:
        p = plants.find(name)
        if not p:
            raise SystemExit(f"{name} isn't in the plant list: pick another for {key}")
        out.append({"name": p["name"], "water": WATER.get(p["water"], "not rated"), "why": why})
    return out


def light_entry(key, prefill):
    """The "Under $5k" version of this style: its own picture, area, ballpark and plants."""
    cost = estimate.compute({"area": prefill.get("area", "front"), "style": key, **light_choices(key)})
    if cost["budget_status"] != "within":
        raise SystemExit(f"the small {key} design costs up to ${cost['high']:,}: not under $5k")
    return {"after": f"examples/light-{key}.jpg", "sqft": light_choices(key)["sqft"], "summary": LIGHT_SUMMARIES[key],
            "estimate": {"low": cost["low"], "high": cost["high"]}, "plants": listed(LIGHT_PLANTS[key], key)}


def big_entry(key, prefill):
    """The $15,000-$30,000 version of this style (ADR-0041)."""
    prefs = {"area": prefill.get("area", "front"), "style": key, **BIG, "features": BIG_FEATURES[key]}
    cost = estimate.compute(prefs)
    if cost["budget_status"] != "within":
        raise SystemExit(f"the big {key} design costs up to ${cost['high']:,}: not under $30k")
    what = "the new walk plus a small patio with two chairs and path lights" if "patio_seating" in prefs["features"] \
        else "the new walk plus path lights and drip irrigation"
    return {"after": f"examples/big-{key}.jpg", "sqft": BIG["sqft"], "what": f"A bigger version: {what}",
            "summary": BIG_SUMMARIES[key], "estimate": {"low": cost["low"], "high": cost["high"]}, "plants": listed(BIG_PLANTS[key], key)}


def style_entry(key, after, prefill):
    sqft = round((prefill["sqft_low"] + prefill["sqft_high"]) / 2 / 10) * 10
    prefs = {"area": prefill.get("area", "front"), "sqft": sqft, "style": key, "change": "balanced",
             "lawn": "replace_part" if prefill.get("has_lawn") else "no_lawn",
             "features": ["path_walkway"] if prefill.get("entry_walk") in ("none", "narrow") else [],
             "budget": "not_sure"}
    cost = estimate.compute(prefs)
    return {"label": STYLES[key]["label"], "after": after, "summary": SUMMARIES[key],
            "estimate": {"low": cost["low"], "high": cost["high"]}, "plants": listed(PLANTS[key], key),
            "light": light_entry(key, prefill), "big": big_entry(key, prefill)}


def main():
    examples = json.loads((ROOT / "web" / "examples" / "examples.json").read_text())
    check = json.loads((ROOT / "samples" / "sample-yard.json").read_text())
    fill = check["prefill"]
    sqft = round((fill["sqft_low"] + fill["sqft_high"]) / 2 / 10) * 10
    keep = ", ".join(k.lower() for k in fill.get("keep_candidates") or [])
    demo = {
        "before": examples["before"],
        "focus": examples.get("focus"),
        "sqft": sqft,
        "check": [
            check["summary"],
            f"About {fill['sqft_low']:,}–{fill['sqft_high']:,} sq ft, judged from {fill['sqft_basis']}",
            {"full_sun": "Full sun", "part_shade": "Part shade", "shade": "Mostly shade"}.get(fill.get("sun"), "Sun: not sure"),
        ] + ([f"Kept as they are: {keep}"] if keep else [])
          + (["A wider walk to the front door is suggested"] if fill.get("entry_walk") in ("none", "narrow") else []),
        "styles": {key: style_entry(key, path, fill) for key, path in examples["after"].items() if key in STYLES},
    }
    out = ROOT / "web" / "examples" / "demo.json"
    out.write_text(json.dumps(demo, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out.relative_to(ROOT)}: {len(demo['styles'])} styles")


if __name__ == "__main__":
    main()
