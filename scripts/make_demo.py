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
from options import BUDGETS, STYLES  # noqa: E402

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


# The "Under $5k" pictures (ADR-0040, scripts/make_light_examples.py): a smaller area, refreshed, without a new walk.
LIGHT = {"sqft": 230, "change": "refresh", "lawn": "no_lawn", "features": [], "budget": "under_5k"}


def lighter_versions(prefs):
    """For each budget this design is over: the lighter version the site's own button would make, and its ballpark."""
    out = {}
    for budget in BUDGETS:
        fitted = estimate.fit_budget({**prefs, "budget": budget})
        if not fitted:
            continue
        new, _, fits = fitted
        if not fits:
            raise SystemExit(f"no lighter version of {prefs['style']} fits {budget}: the demo would promise one")
        how = (["keeping more of the plants already there"] if new["change"] != prefs["change"] else []) \
            + (["without the new walk"] if new["features"] != prefs["features"] else [])
        cost = estimate.compute(new)
        out[budget] = {"how": " and ".join(how), "low": cost["low"], "high": cost["high"]}
    return out


def style_entry(key, after, prefill):
    sqft = round((prefill["sqft_low"] + prefill["sqft_high"]) / 2 / 10) * 10
    prefs = {"area": prefill.get("area", "front"), "sqft": sqft, "style": key, "change": "balanced",
             "lawn": "replace_part" if prefill.get("has_lawn") else "no_lawn",
             "features": ["path_walkway"] if prefill.get("entry_walk") in ("none", "narrow") else [],
             "budget": "not_sure"}
    cost = estimate.compute(prefs)
    listed = []
    for name, why in PLANTS[key]:
        p = plants.find(name)
        if not p:
            raise SystemExit(f"{name} isn't in the plant list: pick another for {key}")
        listed.append({"name": p["name"], "water": WATER.get(p["water"], "not rated"), "why": why})
    return {"label": STYLES[key]["label"], "after": after, "summary": SUMMARIES[key],
            "estimate": {"low": cost["low"], "high": cost["high"]}, "lighter": lighter_versions(prefs), "plants": listed}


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
