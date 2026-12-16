"""Everything a homeowner can choose, how it's validated, and how it reads in prompts.

The front end shows the same keys (web/design.html). The API validates against
these lists; the worker turns them into prompts; estimate.py prices them.
"""

# "palette": plants that grow well here and that Sacramento-area garden centers
# (Home Depot, Lowe's, Green Acres) commonly sell, checked December 2026.
# "focal": the one standout element a designer would build the yard around;
# the plan picks one that fits the photo, the budget and the change level.
STYLES = {
    "california_native": {
        "label": "California native",
        "prompt": "California native garden with drought-tolerant native plants such as manzanita, "
                  "Cleveland sage, deer grass, California fuchsia and California poppy, decomposed granite "
                  "paths, natural boulders and bark mulch",
        "palette": "low spreading 'Pacific Mist' manzanita, Cleveland sage, deer grass, California fuchsia, "
                   "blue-eyed grass, California poppies",
        "focal": "a multi-trunk western redbud set among large weathered granite boulders; or a dry creek bed "
                 "of smooth river rock edged with boulders and crossed by a flat stone slab",
    },
    "modern_low_maintenance": {
        "label": "Modern low-maintenance",
        "prompt": "modern low-maintenance landscape with clean lines, large concrete pavers, gravel, "
                  "ornamental grasses, succulents and agave, black steel edging, minimalist planting",
        "palette": "red yucca, 'Blonde Ambition' blue grama grass, silver-blue agave, Lomandra, clipped "
                   "Westringia, 'Little Ollie' dwarf olive",
        "focal": "a low board-formed concrete seat wall with a wood bench top; or oversized pavers floating in "
                 "black river pebbles; or a multi-trunk strawberry tree (Arbutus unedo)",
    },
    "pollinator_cottage": {
        "label": "Pollinator cottage",
        "prompt": "pollinator cottage garden with lavender, salvia, yarrow, coneflower and other "
                  "flowering perennials, a curving flagstone path and abundant blooms",
        "palette": "lavender 'Provence', Salvia 'May Night', Mexican bush sage, Russian sage, white gaura, "
                   "coneflower, gaillardia, catmint 'Walker's Low', yarrow 'Moonshine', Salvia 'Hot Lips'",
        "focal": "a black metal garden arbor with star jasmine where the path starts at the sidewalk; "
                 "or a stone birdbath half surrounded by flowers",
    },
    "family_lawn_lite": {
        "label": "Family lawn-lite",
        "prompt": "family-friendly yard with a small neat lawn area, durable groundcover, "
                  "water-wise borders, a shade tree and an open play space",
        "palette": "tall fescue lawn, dwarf pittosporum, Westringia, Lomandra, coreopsis, Abelia "
                   "'Kaleidoscope', Dymondia (walkable groundcover); nothing thorny or toxic",
        "focal": "a multi-trunk 'Natchez' crape myrtle shading part of the lawn; or a low natural-stone "
                 "seat wall wrapping one side of the lawn",
    },
}

AREAS = {"front": "Front yard", "back": "Back yard"}

BUDGETS = {
    "under_5k": {"label": "Under $5,000", "max": 5000},
    "5k_15k": {"label": "$5,000-$15,000", "max": 15000},
    "15k_30k": {"label": "$15,000-$30,000", "max": 30000},
    "over_30k": {"label": "$30,000+", "max": None},
    "not_sure": {"label": "Not sure yet", "max": None},
}

USES = {
    "curb_appeal": {"label": "Curb appeal", "prompt": "strong curb appeal"},
    "entertaining": {"label": "Entertaining", "prompt": "space for entertaining guests"},
    "kids_play": {"label": "Kids' play", "prompt": "a safe open play area for children"},
    "pets": {"label": "Pets", "prompt": "durable pet-friendly surfaces"},
    "grow_food": {"label": "Growing food", "prompt": "edible plants and herbs"},
    "relax_privacy": {"label": "Relaxing and privacy", "prompt": "a quiet private retreat with screening plants"},
}

FEATURES = {
    "patio_seating": {"label": "Patio or seating", "prompt": "a paved patio with outdoor seating"},
    "path_walkway": {"label": "Path or walkway", "prompt": "a defined garden path"},
    "shade_tree": {"label": "Shade tree", "prompt": "a young shade tree"},
    "vegetable_beds": {"label": "Vegetable beds", "prompt": "raised wooden vegetable beds"},
    "lighting": {"label": "Outdoor lighting", "prompt": "subtle landscape path lighting"},
    "fire_pit": {"label": "Fire pit", "prompt": "a round fire pit with seating"},
    "synthetic_turf": {"label": "Artificial turf", "prompt": "a neat artificial turf area"},
    "drip_irrigation": {"label": "Drip irrigation", "prompt": ""},
}

LAWN = {
    "replace_all": {"label": "Replace all of the lawn", "prompt": "the existing lawn fully replaced with planting beds and hardscape"},
    "replace_part": {"label": "Replace part of the lawn", "prompt": "a smaller lawn with new planting beds around it"},
    "keep": {"label": "Keep the lawn", "prompt": "the existing lawn kept and refreshed"},
    "no_lawn": {"label": "There's no lawn", "prompt": ""},
}

SUN = {
    "full_sun": "Full sun (6+ hours)",
    "part_shade": "Part shade",
    "shade": "Mostly shade",
    "not_sure": "Not sure",
}

UPKEEP = {
    "weekly": "Happy to garden weekly",
    "occasional": "A few times a year",
    "minimal": "Almost never",
    "not_sure": "Not sure",
}

COLORS = {
    "cool": {"label": "Cool purples and blues", "prompt": "a cool palette of purple, blue and silver"},
    "warm": {"label": "Warm reds, oranges and yellows", "prompt": "a warm palette of red, orange and yellow blooms"},
    "white_green": {"label": "Whites and greens", "prompt": "a calm palette of white flowers and green foliage"},
    "no_pref": {"label": "No preference", "prompt": ""},
}

AVOID = {
    "pet_toxic": "Plants toxic to pets",
    "thorny": "Thorny or spiky plants",
    "high_pollen": "High-pollen plants",
    "bee_attracting": "Plants that attract lots of bees",
}

# How much the design changes. Tells the designer's brief how far to go and
# scales the cost estimate.
CHANGE = {
    "refresh": {"label": "Refresh what I have", "cost_factor": 0.6,
                "brief": "Keep the existing layout and most existing plants; refresh beds, mulch and edges, "
                         "and replace only tired lawn or bare areas."},
    "balanced": {"label": "Balanced", "cost_factor": 0.85,
                 "brief": "Keep healthy trees and large shrubs; redesign the lawn and planting beds."},
    "makeover": {"label": "Full makeover", "cost_factor": 1.0,
                 "brief": "Redesign all lawn, beds and small plants; keep only trees and the items the "
                          "homeowner asked to keep."},
}

# Common plants that are toxic to cats or dogs (ASPCA lists). Used to drop
# suggestions when the homeowner asks to avoid them; the model is also told.
PET_TOXIC_WORDS = (
    "oleander", "sago", "foxglove", "lily", "lilies", "azalea", "rhododendron", "yew", "castor",
    "lantana", "milkweed", "daffodil", "tulip", "hydrangea", "nandina", "heavenly bamboo",
    "wisteria", "morning glory", "datura", "angel's trumpet", "brugmansia", "euonymus", "privet",
)


class InvalidPrefs(ValueError):
    pass


def _one(form, key, choices, default=None):
    value = form.get(key)
    if value in (None, "") and default:
        value = default
    value = str(value or "")
    if value not in choices:
        raise InvalidPrefs(key)
    return value


def _many(form, key, choices, limit):
    values = form.get(key) or []
    if not isinstance(values, list) or len(values) > limit or any(v not in choices for v in values):
        raise InvalidPrefs(key)
    return sorted(set(values))


def validate_prefs(form, keep_candidates=()):
    """Return clean preferences with display labels. Raise InvalidPrefs(field)."""
    try:
        sqft = int(form.get("sqft"))
    except (TypeError, ValueError):
        raise InvalidPrefs("sqft")
    if not 50 <= sqft <= 20000:
        raise InvalidPrefs("sqft")
    keep = form.get("keep") or []
    allowed_keep = {str(k) for k in keep_candidates}
    if not isinstance(keep, list) or len(keep) > 6 or any(str(k) not in allowed_keep for k in keep):
        raise InvalidPrefs("keep")
    prefs = {
        "area": _one(form, "area", AREAS),
        "sqft": sqft,
        "sqft_source": "estimate" if form.get("sqftFromEstimate") is True else "homeowner",
        "style": _one(form, "style", STYLES),
        "budget": _one(form, "budget", BUDGETS, "not_sure"),
        "uses": _many(form, "uses", USES, len(USES)),
        "features": _many(form, "features", FEATURES, len(FEATURES)),
        "keep": [str(k)[:60] for k in keep],
        "lawn": _one(form, "lawn", LAWN, "no_lawn"),
        "sun": _one(form, "sun", SUN, "not_sure"),
        "upkeep": _one(form, "upkeep", UPKEEP, "not_sure"),
        "colors": _one(form, "colors", COLORS, "no_pref"),
        "avoid": _many(form, "avoid", AVOID, len(AVOID)),
        "change": _one(form, "change", CHANGE, "balanced"),
        "notes": " ".join(str(form.get("notes", "")).split())[:200],
    }
    prefs["labels"] = labels(prefs)
    return prefs


def labels(p):
    return {
        "area": AREAS[p["area"]],
        "style": STYLES[p["style"]]["label"],
        "budget": BUDGETS[p["budget"]]["label"],
        "uses": [USES[u]["label"] for u in p["uses"]],
        "features": [FEATURES[f]["label"] for f in p["features"]],
        "lawn": LAWN[p["lawn"]]["label"],
        "sun": SUN[p["sun"]],
        "upkeep": UPKEEP[p["upkeep"]],
        "colors": COLORS[p["colors"]]["label"],
        "avoid": [AVOID[a] for a in p["avoid"]],
        "change": CHANGE[p["change"]]["label"],
    }


def describe(p):
    """Plain-language summary of the preferences, for the planning model and emails."""
    lab = p["labels"]
    lines = [
        f"Area: {lab['area']}, about {p['sqft']} sq ft",
        f"Style: {lab['style']}",
        f"Budget: {lab['budget']}",
        f"Lawn: {lab['lawn']}",
        f"Sun: {lab['sun']}",
        f"Upkeep: {lab['upkeep']}",
        f"How much change: {lab['change']}",
    ]
    if lab["uses"]:
        lines.append("Uses: " + ", ".join(lab["uses"]))
    if lab["features"]:
        lines.append("Wanted features: " + ", ".join(lab["features"]))
    if p["keep"]:
        lines.append("Keep as is: " + ", ".join(p["keep"]))
    if p["colors"] != "no_pref":
        lines.append(f"Colors: {lab['colors']}")
    if lab["avoid"]:
        lines.append("Avoid: " + ", ".join(lab["avoid"]))
    return "\n".join(lines)
