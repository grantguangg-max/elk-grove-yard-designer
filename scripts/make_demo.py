"""Build web/examples/demo.json: the interactive demo's content (ADR-0027, ADR-0044).

The demo (web/demo.html) walks a visitor through a design of the example home with no model calls. The home is an invented one: say
"example", never "real". The pictures are YardViz designs of web/examples/home-before.jpg, one per style and budget
(scripts/make_home_budgets.py), and the ballparks come from the same estimate the site uses. Run it again whenever the
pictures or the rates change:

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
SQFT = 470                        # lawn and beds, from the outlines of the photo
CHECK = [                         # what the photo check found, in short
    "A two-story home with a patchy lawn, a big shade tree and older shrubs by the porch",
    f"About {SQFT} sq ft of lawn and beds",
    "Full sun",
    "Kept as they are: the shade tree, the shrubs by the porch",
    "A walk from the sidewalk to the front door is suggested",
]
# Added by hand to the pictures' estimate. Ballparks from published prices, December 2026 (ADR-0044).
WALLS_AND_FOUNTAIN = tuple(sum(x) for x in zip(estimate.FEATURE_ADDERS["seat_walls"], estimate.FEATURE_ADDERS["fountain"]))
VERSIONS = {"under_5k": "light", "5k_15k": "mid", "15k_30k": "big", "over_30k": "luxe"}

WALK, SEATS, LIGHTS, TREE, DRIP = "path_walkway", "patio_seating", "lighting", "shade_tree", "drip_irrigation"


def choices(version, style):
    """What this picture shows, as the site's own choices."""
    family, modern = style == "family_lawn_lite", style == "modern_low_maintenance"
    lawn = "replace_part" if family else "replace_all"
    if version == "light":
        sqft = {"california_native": 450, "modern_low_maintenance": 320}.get(style, SQFT)
        return {"sqft": sqft, "change": "refresh", "lawn": "replace_part", "features": []}
    if version == "mid":
        return {"sqft": SQFT, "change": "balanced" if modern else "makeover", "lawn": lawn, "features": [TREE] if family else []}
    features = [WALK, LIGHTS, TREE] + ([] if modern and version == "big" else [SEATS]) + ([DRIP] if version == "luxe" else [])
    return {"sqft": SQFT, "change": "makeover", "lawn": lawn, "features": features}


GREEN = "The picture shows the lawn green again. Reviving it isn't in this price."
# These pictures were made with a changed brief, before the form had both (ADR-0055).
NOT_YET = "You can ask for stone walls and a fountain in your own design too."
SMALL = "First phase: one new flower bed, and the rest of the lawn stays."
WHAT = {
    "light": dict.fromkeys(STYLES, f"{SMALL} {GREEN}"),
    "mid": {
        "california_native": "New plants instead of the lawn. The tree and the old shrubs stay, and there is no new walk or patio.",
        "modern_low_maintenance": "New plants and gravel instead of the lawn. The tree and the old shrubs stay, and there is no new walk or patio.",
        "pollinator_cottage": "New flowers instead of the lawn. The tree and the old shrubs stay, and there is no new walk or patio.",
        "family_lawn_lite": f"New beds and a small flowering tree around a lawn that stays. {GREEN}",
    },
    "big": {
        "california_native": "New plants, a flagstone walk, a small patio with two chairs, a redbud and path lights. The boulders and the "
                             "little table aren't in this price.",
        "modern_low_maintenance": "New plants, a paver walk, a slim olive tree and path lights.",
        "pollinator_cottage": "New flowers, a flagstone walk, a small patio with two chairs, a redbud and path lights.",
        "family_lawn_lite": f"New plants, a flagstone walk, a small patio with two chairs, a redbud and path lights. {GREEN}",
    },
    "luxe": {
        "california_native": "Everything: stone seat walls, a rock fountain, a curved flagstone walk, a patio with two chairs, a redbud and "
                             f"warm lights. The little table isn't in this price. {NOT_YET}",
        "modern_low_maintenance": "Everything: stone seat walls, a dark stone fountain, a wide paver walk, a patio with two chairs, an olive "
                                  f"tree and warm lights. {NOT_YET}",
        "pollinator_cottage": "Everything: curved stone seat walls, a stone fountain, a flagstone walk, a patio with two chairs, a redbud "
                              f"and warm lights. {NOT_YET}",
        "family_lawn_lite": "Everything: stone seat walls, a stone fountain, a flagstone walk, a patio with two chairs, a redbud and warm "
                            f"lights. {GREEN} {NOT_YET}",
    },
}

SUMMARIES = {
    "light": {
        "california_native": "Poppies, sage and native grasses in one curved bed by the driveway.",
        "modern_low_maintenance": "Rows of blue agaves and fine grasses along the sidewalk.",
        "pollinator_cottage": "A curved border of lavender, coneflowers and yarrow for bees and butterflies.",
        "family_lawn_lite": "A bright bed by the driveway, and plenty of lawn left to play on.",
    },
    "mid": {
        "california_native": "Sage, poppies and red fuchsia around natural boulders, where the lawn was.",
        "modern_low_maintenance": "Blue agaves and fine grasses in clean groups, set in tan gravel.",
        "pollinator_cottage": "Coneflowers, lavender and blanket flowers from the porch to the sidewalk.",
        "family_lawn_lite": "A neat lawn to play on, with flowers and soft shrubs around it.",
    },
    "big": {
        "california_native": "A stone walk through sage and poppies, and two chairs under the big tree.",
        "modern_low_maintenance": "A straight paver walk between big blue agaves and soft grasses.",
        "pollinator_cottage": "A stone walk through lavender and coneflowers, and two chairs under the big tree.",
        "family_lawn_lite": "A stone walk to the door, a place to sit, and a small lawn to play on.",
    },
    "luxe": {
        "california_native": "A native garden with stone walls to sit on and the sound of water by the walk.",
        "modern_low_maintenance": "Clean stone walls, big agaves and water running over dark stone.",
        "pollinator_cottage": "Stone walls full of flowers, with a fountain and a pink redbud by the door.",
        "family_lawn_lite": "Stone walls and a fountain, with a small lawn and a place to sit and watch.",
    },
}

WHY = {
    "California poppy": "Bright orange spring color that reseeds itself",
    "Cleveland sage": "Fragrant purple flowers in spring, silver leaves all year",
    "Deer grass": "Fine fountains of grass that move in the wind",
    "California fuchsia": "Orange-red flowers for hummingbirds in late summer",
    "Blue-eyed grass": "Small blue flowers in spring at the front of the bed",
    "John Dourley manzanita": "Low, blue-green mounds all year",
    "Western redbud": "A small tree with pink flowers in early spring",
    "Blue Glow agave": "Sculptural blue rosettes, the accent of this style",
    "Blue grama": "Fine tufts of grass in neat groups",
    "Red yucca": "Tall coral flower spikes over grassy clumps",
    "Coast rosemary": "Soft, gray-green shrubs that need little care",
    "Katrinus Deluxe mat rush": "Tidy green tufts all year",
    "Grosso lavender": "Purple summer spikes that bees love",
    "May Night salvia": "Deep purple spikes in late spring",
    "Purple coneflower": "Pink summer flowers for bees and butterflies",
    "Moonshine yarrow": "Flat yellow flower heads for butterflies",
    "Walker's Low catmint": "Long-blooming lavender-blue mounds",
    "Blanket flower": "Red and gold flowers all summer",
    "Russian sage": "Airy blue haze at the back of the bed",
    "Lanceleaf coreopsis": "Cheerful yellow flowers in spring",
    "Sunshine Daydream abelia": "Colorful leaves and small flowers by the porch",
    "Dymondia": "A walkable silver groundcover",
    "Crape myrtle": "A small tree with white summer flowers",
}
NATIVE = ["California poppy", "Cleveland sage", "Deer grass", "California fuchsia", "Blue-eyed grass"]
MODERN = ["Blue Glow agave", "Blue grama", "Red yucca", "Coast rosemary"]
FLOWERS = ["Grosso lavender", "May Night salvia", "Purple coneflower", "Moonshine yarrow", "Walker's Low catmint"]
FAMILY = ["Lanceleaf coreopsis", "Sunshine Daydream abelia", "Coast rosemary", "Katrinus Deluxe mat rush"]
PLANTS = {          # what the pictures show, from their own plans; each name is in the checked plant list, so its water use is known
    "light": {"california_native": NATIVE, "modern_low_maintenance": MODERN, "pollinator_cottage": [*FLOWERS, "Blanket flower"],
              "family_lawn_lite": [*FAMILY, "Dymondia"]},
    "mid": {"california_native": [*NATIVE, "John Dourley manzanita"], "modern_low_maintenance": [*MODERN, "Katrinus Deluxe mat rush"],
            "pollinator_cottage": [*FLOWERS, "Blanket flower"], "family_lawn_lite": ["Crape myrtle", *FAMILY]},
    "big": {"california_native": ["Western redbud", *NATIVE, "John Dourley manzanita"],
            "modern_low_maintenance": [*MODERN, "Katrinus Deluxe mat rush"],
            "pollinator_cottage": ["Western redbud", *FLOWERS, "Blanket flower"], "family_lawn_lite": ["Western redbud", *FAMILY, "Dymondia"]},
}
PLANTS["luxe"] = PLANTS["big"]


def listed(names, key):
    out = []
    for name in names:
        p = plants.find(name)
        if not p:
            raise SystemExit(f"{name} isn't in the plant list: pick another for {key}")
        out.append({"name": p["name"], "water": WATER.get(p["water"], "not rated"), "why": WHY[name]})
    return out


def entry(budget, style):
    """One picture: its area, its ballpark, what is in it and its plants."""
    version = VERSIONS[budget]
    cost = estimate.compute({"area": "front", "style": style, "budget": budget, **choices(version, style)})
    if cost["budget_status"] not in ("within", ""):
        raise SystemExit(f"the {version} {style} design costs up to ${cost['high']:,}: over its budget")
    low, high = cost["low"], cost["high"]
    if version == "luxe":
        low, high = estimate._round(low + WALLS_AND_FOUNTAIN[0]), estimate._round(high + WALLS_AND_FOUNTAIN[1])
    return {"after": f"examples/home-{version}-{style}.jpg", "sqft": int(round(cost["planted_sqft"], -1)), "what": WHAT[version][style],
            "summary": SUMMARIES[version][style], "estimate": {"low": low, "high": high}, "plants": listed(PLANTS[version][style], style)}


def build():
    examples = json.loads((ROOT / "web" / "examples" / "examples.json").read_text())
    return {"before": examples["before"], "focus": examples.get("focus"), "sqft": SQFT, "check": CHECK,
            "styles": {key: {"label": STYLES[key]["label"], "budgets": {b: entry(b, key) for b in VERSIONS}}
                       for key in examples["after"] if key in STYLES}}


def main():
    demo = build()
    out = ROOT / "web" / "examples" / "demo.json"
    out.write_text(json.dumps(demo, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out.relative_to(ROOT)}: {len(demo['styles'])} styles")
    for key, s in demo["styles"].items():
        print(key, {b: (v["estimate"]["low"], v["estimate"]["high"], v["sqft"]) for b, v in s["budgets"].items()})


if __name__ == "__main__":
    main()
