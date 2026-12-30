"""Build web/examples/sample-plan.json: the public sample of what the Project Pass delivers (ADR-0062, ADR-0044).

It shows the example home of the homepage: the California native design at $15k-30k. The words, the plants and the made-up tape
measurements are below. Every number comes from the site's own code, so run it again when a rate, a width or a rule changes:

    python scripts/make_sample_plan.py

It makes no model calls and needs no AWS account.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))

import estimate  # noqa: E402
import plan  # noqa: E402
import plant_facts  # noqa: E402
import plants  # noqa: E402
import quantities  # noqa: E402
from make_demo import SQFT, choices  # noqa: E402

WATER = {"VL": "very low", "LO": "low"}
STYLE, SIZE = "california_native", (1126, 844)
PHOTO, DESIGN = "/examples/home-before.jpg", f"/examples/home-big-{STYLE}.jpg"

PREFS = {
    "area": "front", "style": STYLE, "budget": "15k_30k", **choices("big", STYLE),
    "uses": ["curb_appeal"], "sun": "full_sun", "upkeep": "minimal", "colors": "cool", "avoid": [], "notes": "", "keep": [],
    "labels": {"area": "Front yard", "style": "California native", "budget": "$15,000-$30,000", "uses": ["Curb appeal"],
               "features": ["Path or walkway", "Lighting", "Shade tree", "Patio or seating"], "lawn": "Replace all of the lawn",
               "sun": "Full sun (6+ hours)", "upkeep": "Almost never", "colors": "Cool purples and blues", "avoid": [], "change": "Full makeover"},
}

# name: (why, how many of it next to the others, pot, where). The quantities are worked out from the beds.
PLANTS = {
    "John Dourley manzanita": ("Low, blue-green mounds all year", 2, "5 gallon", "by the porch and at the left edge"),
    "Cleveland sage": ("Fragrant purple flowers in spring, silver leaves all year", 2, "5 gallon", "beside the driveway"),
    "Deer grass": ("Fine fountains of grass that move in the wind", 4, "1 gallon", "left of the walk"),
    "Western redbud": ("A small tree with pink flowers in early spring", 1, "15 gallon", "between the front door and the garage"),
    "California fuchsia": ("Orange-red flowers for hummingbirds in late summer", 2, "1 gallon", "beside the driveway, near the sidewalk"),
    "Blue-eyed grass": ("Small blue flowers in spring at the front of the bed", 6, "1 gallon", "right of the walk, near the sidewalk"),
    "California poppy": ("Bright orange spring color that reseeds itself", 1, "seed", "along the walk, scattered"),
}

WORDS = {
    "design_summary": "The patchy front lawn becomes a California native garden: deer grass and manzanita around a small stone patio under the big tree, "
                      "Cleveland sage and California fuchsia along the driveway, and poppies beside the walk. A flagstone walk leads from the sidewalk "
                      "to the front door, with a western redbud next to it. Granite mulch ties the beds together.",
    "zones": [
        {"where": "left of the walk", "design": "deer grass and John Dourley manzanita, with poppies seeded between them; the big shade tree and the old shrubs by the porch stay"},
        {"where": "under the big tree", "design": "a small stone patio with room for two chairs"},
        {"where": "between the walk and the driveway", "design": "one western redbud near the front door, then Cleveland sage, California fuchsia and blue-eyed grass toward the sidewalk"},
        {"where": "from the sidewalk to the front door", "design": "a flagstone walk with path lights on both sides"},
    ],
    "materials": ["Flagstone walk and patio", "Decomposed granite mulch, 3 inches deep", "Low-voltage path lights", "Drip irrigation with a smart controller"],
    "care": "Water new plants deeply once a week for the first summer, then every two to three weeks. Cut back the sage and fuchsia lightly in late fall and "
            "comb the dry leaves out of the deer grass; leave the redbud unpruned except for dead wood.",
}
MATERIALS = [
    {"item": "Decomposed granite mulch, 3 inches deep", "quantity": 1, "unit": "cubic yards"},
    {"item": "Flagstone, 1.5-inch, for the walk and patio", "quantity": 2.5, "unit": "tons"},
    {"item": "Low-voltage path light kit", "quantity": 1, "unit": "kit"},
    {"item": "Drip irrigation kit with smart controller", "quantity": 1, "unit": "kit"},
    {"item": "Landscape edging", "quantity": 60, "unit": "linear feet"},
]
TIPS = ["Plant in October or November so roots settle in with the winter rain.",
        "Buy 1 extra of the smaller plants, for the ones that don't make it.",
        "Scatter poppy seed in fall and rake it in lightly; it won't come up under thick mulch."]
PATIO_AND_LIGHTS = ("patio_seating", "lighting")          # the second phase

# A made-up tape: the photo gives the proportions, and the beds come to the same size as the design's.
YARD = {"width": 41, "depth": 20.5, "drive": {"side": "right", "width": 17}, "walk": {"on": True, "left": 15, "width": 3.5}, "lawn": {"width": 0},
        "strip": {"depth": 0}, "spots": [{"x": 2.5, "y": 2.5, "w": 4.5, "kind": "shrub"}, {"x": 8, "y": 2, "w": 4, "kind": "shrub"}, {"x": 0.8, "y": 8, "w": 3, "kind": "tree"}]}
# Where the design picture shows things, in its own pixels: left, top, right, bottom. Read by eye.
SEEN = [
    ("garage_door", 675, 333, 978, 480), ("front_door", 440, 349, 486, 466), ("walk", 405, 470, 625, 718), ("sidewalk", 0, 680, 1126, 843),
    ("Western redbud", 557, 305, 727, 520), ("Cleveland sage", 637, 468, 820, 572),
    ("John Dourley manzanita", 0, 543, 188, 655), ("John Dourley manzanita", 388, 478, 455, 525),
    ("Deer grass", 232, 588, 370, 695), ("Deer grass", 276, 535, 378, 592), ("Deer grass", 178, 540, 245, 592), ("Deer grass", 318, 490, 378, 528),
    ("California fuchsia", 716, 540, 890, 645), ("Blue-eyed grass", 610, 592, 680, 645), ("Blue-eyed grass", 675, 610, 762, 678),
    ("California poppy", 372, 525, 468, 588), ("California poppy", 352, 590, 438, 668), ("California poppy", 30, 600, 192, 712), ("California poppy", 557, 537, 665, 610),
    ("boulder", 180, 598, 246, 660), ("boulder", 655, 565, 718, 603), ("boulder", 782, 645, 838, 673), ("patio", 140, 520, 375, 560),
]


def seen():
    things = []
    for what, left, top, right, bottom in SEEN:
        box = [round(top / SIZE[1] * 1000), round(left / SIZE[0] * 1000), round(bottom / SIZE[1] * 1000), round(right / SIZE[0] * 1000)]
        thing = {"kind": "plant", "name": what} if what in PLANTS else {"kind": what}
        if what == "sidewalk":
            thing["ends"] = [round(743 / SIZE[1] * 1000), round(680 / SIZE[1] * 1000)]      # its near edge slants: the photo is taken from the left
        things.append({**thing, "box": box})
    return {"size": list(SIZE), "things": things}


def phasing(parts, cost):
    """Two phases that add up to the ballpark."""
    later = [p for p in parts if p["label"] in {estimate.FEATURE_LABELS[f] for f in PATIO_AND_LIGHTS}]
    low, high = (sum(p[k] for p in later) for k in ("low", "high"))
    return (f"Phase 1, about ${cost['low'] - low:,}\u2013${cost['high'] - high:,}: remove the lawn, lay the flagstone walk, add drip irrigation, and plant and mulch the beds. "
            f"Phase 2, about ${low:,}\u2013${high:,}, when the budget allows: the stone patio and the path lights; the patio's place stays mulched until then.")


def build():
    facts = {n: plants.find(n) for n in PLANTS}
    listed = [{"name": n, "water": WATER[facts[n]["water"]], "why": why} for n, (why, *_) in PLANTS.items()]
    rows = [{"name": n, "botanical_name": facts[n]["botanical"], "quantity": count, "container": pot, "mature_width_ft": facts[n]["width"], "where": where}
            for n, (_, count, pot, where) in PLANTS.items()]
    shop = quantities.sized({"version": plan.LIST_VERSION, "plants": rows, "materials": MATERIALS, "tips": TIPS}, PREFS)
    cost = estimate.compute(PREFS)
    parts = estimate.parts(PREFS, cost)
    cost = {**cost, "note": cost["note"] + " The boulders and the little table in the picture aren't in this price."}
    analysis = {**WORDS, "phasing": phasing(parts, cost), "plants": listed}
    return {
        "id": "sample", "created_at": 1797811200, "prefs": PREFS, "analysis": analysis, "estimate": cost, "estimate_parts": parts,
        "image_size": list(SIZE), "before_url": PHOTO, "after_url": DESIGN, "download_before": PHOTO, "download_after": DESIGN,
        "shopping": {**shop, "plants": [{**p, "look": plant_facts.drawing(p["name"])} for p in shop["plants"]]},
        "rebate": plan.rebate({"prefs": PREFS, "analysis": analysis}, shop), "yard": YARD, "seen": seen(),
    }


if __name__ == "__main__":
    out = ROOT / "web" / "examples" / "sample-plan.json"
    out.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n")
    print("wrote", out.relative_to(ROOT))
