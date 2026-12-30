"""Everything a homeowner can choose, how it's validated, and how it reads in prompts.

The front end shows the same keys (web/design.html). The API validates against
these lists; the worker turns them into prompts; estimate.py prices them.
"""
import re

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
        "palette": "low spreading 'John Dourley' manzanita, Cleveland sage, deer grass, California fuchsia, "
                   "blue-eyed grass, California poppies",
        "focal": "a multi-trunk western redbud set among large weathered granite boulders; or a dry creek bed "
                 "of smooth river rock edged with boulders and crossed by a flat stone slab",
    },
    "modern_low_maintenance": {
        "label": "Modern low-maintenance",
        "prompt": "modern low-maintenance landscape with clean lines, large concrete pavers, gravel, "
                  "ornamental grasses, succulents and agave, black steel edging, minimalist planting",
        "palette": "red yucca, 'Blonde Ambition' blue grama grass, silver-blue agave, Lomandra 'Katrinus Deluxe', clipped "
                   "Westringia, 'Little Ollie' dwarf olive",
        "focal": "a block of silver-blue agaves in dark gravel; or oversized pavers floating in "
                 "black river pebbles; or a multi-trunk strawberry tree (Arbutus unedo)",
        # v23.1: without this, the picture drifts to boulders and mixed flowers (cottage or native).
        "avoid": "clusters of boulders, mixed flower borders, wildflowers, loose meadow planting and curving beds; "
                 "use 3 or 4 plants repeated in rows or blocks, in a calm palette of greens, silvers and one accent",
    },
    "pollinator_cottage": {
        "label": "Pollinator cottage",
        "prompt": "pollinator cottage garden with lavender, salvia, yarrow, blanket flower and other "
                  "flowering perennials, a curving flagstone path and abundant blooms",
        "palette": "Grosso lavender, penstemon 'Margarita BOP', Mexican bush sage, Russian sage, white gaura, "
                   "Santa Barbara daisy, gaillardia, catmint 'Walker's Low', yarrow 'Moonshine', Salvia 'Hot Lips'",
        "focal": "a small multi-trunk western redbud underplanted with a sweep of lavender; "
                 "or a deep, layered drift of lavender, yarrow and salvia framing the way to the door",
    },
    "family_lawn_lite": {
        "label": "Family lawn-lite",
        "prompt": "family-friendly yard with a small neat lawn area, durable groundcover, "
                  "water-wise borders, a shade tree and an open play space",
        "palette": "tall fescue lawn, 'Little John' bottlebrush, Westringia, Lomandra 'Katrinus Deluxe', lanceleaf "
                   "coreopsis, 'Sunshine Daydream' abelia, Dymondia (walkable groundcover); nothing thorny or toxic",
        "focal": "a multi-trunk 'Natchez' crape myrtle shading part of the lawn; or a generous curved "
                 "bed of flowering shrubs wrapping one side of the lawn",
    },
}

AREAS = {"front": "Front yard", "back": "Back yard", "left": "Left side yard", "right": "Right side yard",
         "strip": "Parkway strip", "other": "Other area"}  # "other" carries the homeowner's own name (ADR-0020)
SIDE_AREAS = ("left", "right")

# What a side yard is for (ADR-0020). Side yards are mostly for getting through.
SIDE_USES = {
    "utility": {"label": "Utility", "prompt": "a practical utility side yard: a clear 3 to 4 ft gravel or paver path "
                "the full length to the gate, a tidy gravel pad for the trash bins, and tough low plants along the "
                "fence; the AC unit, gate, meters and hose bib stay clear and reachable"},
    "path": {"label": "Path with narrow plantings", "prompt": "a 3 ft stepping-stone or gravel path the full length "
             "of the side yard, with a narrow planting bed of slim upright and low plants along the fence"},
    "dog": {"label": "Dog run", "prompt": "a durable dog run: decomposed granite or pea gravel ground, pet-safe "
            "plants only along the fence, and shade where it fits"},
    "edible": {"label": "Edibles or storage", "prompt": "narrow raised beds along the sunniest fence with a clear "
               "path beside them, or a tidy pad for a small shed or bins"},
}
SIDE_KEEP = ["AC unit", "Side gate", "Trash bins", "Hose bib", "Gas and water meters"]
SIDE_RULE = ("This is a side yard, mainly for getting through: keep a clear path at least 3 ft wide from end to end, "
             "keep the gate usable, no turf, and nothing tall in front of windows. Raised beds, walls, fences, paving and "
             "equipment already in the photo stay exactly where they are, at the same size: don't add, move or mirror any.")

# v27: told to keep the concrete and to make a stepping-stone path, both designs of one home took out part of the concrete.
SIDE_WALK_STAYS = ("The paved walk that is already there is the way through. All of it stays: the same material, the same width and "
                   "the same edges, bare and uncovered. Add no second path, stepping stones or pavers, on it or beside it. Only the "
                   "unpaved ground beside it changes: a narrow planting bed of slim upright and low plants, in mulch or gravel.")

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
    "path_walkway": {"label": "Path or walkway", "prompt": ""},  # its own line in the brief: see entry_walk()
    "shade_tree": {"label": "Shade tree", "prompt": "a young shade tree"},
    "vegetable_beds": {"label": "Vegetable beds", "prompt": "raised wooden vegetable beds"},
    "lighting": {"label": "Outdoor lighting", "prompt": "subtle landscape path lighting"},
    "fire_pit": {"label": "Fire pit", "prompt": "a round fire pit with seating"},
    "seat_walls": {"label": "Stone seat walls", "prompt": "two low stone walls to sit on, each about 12 feet long and 18 inches high with a flat stone cap, fully inside "
                                                          "the beds and clear of the driveway and the walks, with only low plants in front of them"},
    "fountain": {"label": "Fountain", "prompt": "one stone garden fountain with running water as the focal point, 3 to 4 feet high, in a bed and "
                                                "clear of every door, walk, the driveway and the plants that stay"},
    "synthetic_turf": {"label": "Artificial turf", "prompt": "a neat artificial turf area"},
    "drip_irrigation": {"label": "Drip irrigation", "prompt": ""},
}

LAWN = {
    "replace_all": {"label": "Replace all of the lawn", "prompt": "the existing lawn fully replaced with planting beds, mulch and gravel"},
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


PHOTO_SHOWS = {"front": "the photo shows the front of the house", "back": "the photo shows the back of the house",
               "side": "the photo shows a side yard"}


def path_kind(prefs):
    """Which kind of path suits this yard. The homeowner's area, except a named area
    follows what the photo check saw: "Front yard side" may well show the front door (v21.1)."""
    area = prefs.get("area")
    if area == "other" and prefs.get("photo_area") in PHOTO_SHOWS:
        return {"front": "front", "back": "back", "side": "left"}[prefs["photo_area"]]
    return area


def walkway_line(prefs):
    """What "Path or walkway" means for this yard, for the planner and the image model."""
    if "path_walkway" not in prefs.get("features", []):
        return ""
    kind = path_kind(prefs)
    if kind in SIDE_AREAS:
        return ("Path: a 3 ft wide path the full length of the side yard to the gate, in gravel, decomposed granite "
                "or stepping stones, with clean edging. Keep it clear of plants, boulders and turf.")
    if kind != "front":
        return ("Path: a 3 to 4 ft wide path from the back door or patio out into the garden, to the focal point or the place "
                "to sit, in a material that suits the style (decomposed granite, flagstone or concrete pavers), with clean "
                "edging. Keep it clear of plants, boulders and turf.")
    if prefs.get("walk_there"):          # v28: a second walk was drawn beside the first one, and then over it
        return ("Path: a walk already runs from the sidewalk to the front door. It stays as it is, in the same material and width, with all "
                "its steps, and there is no second walk beside it. The new path is a 3 ft wide one that branches off it, along "
                "the front beds to the driveway or a side gate, in a material that suits the style (decomposed granite, flagstone or "
                "concrete pavers), with clean edging. Keep it clear of plants, boulders and turf.")
    return ("Entry walk: a 4 ft wide walk from the sidewalk to the porch steps (or, if the porch is reached from the "
            "driveway, a wider landing from the driveway to the steps), straight or in one gentle curve, in a material "
            "that suits the style (decomposed granite, flagstone or concrete pavers), with clean edging. Its upper end is centered on the "
            "front door and no wider than the porch opening, never off to one side. "
            # v28.1: on a yard with a short walk from the door to the driveway, the new one ended in front of the window beside the door.
            + (f"The front door is about {prefs['door_at']}% of the way across the photo from its left edge, and the walk ends right below it. "
               if prefs.get("door_at") else "")
            + ("A short walk already leads from the door to the driveway. It stays, and the new walk joins it right below the door, with no "
               "plants between them. " if prefs.get("short_walk") else "") + "It splits the "
            "planting into beds on each side and stays clear of plants, boulders and turf.")


ENTRY_RULE = ("Keep the way to the front door clear and inviting: never put boulders, turf, plants, planters or "
              "furniture on the walk, the landing or the steps, or between the driveway and the porch steps. Every "
              "existing walk, landing and step stays exactly as it is, in the same material, and still connects "
              "the front door to the driveway and the sidewalk as it does now; a new path may be added beside "
              "them, never on top of them.")
# v28: Grant saw new beds in front of the house next door, twice.
NEIGHBOR_RULE = ("Nothing changes on the neighbors' ground: no new plant, tree, bed, rock, mulch or paving there. Where no fence marks the lot "
                 "line, this lot ends about 4 feet past the outer corner of this house or garage, on the left and on the right, also when the "
                 "lawn runs on toward the next house. The narrow piece between the driveway and that line stays as it is in the photo, unless it is clearly wide "
                 "ground of this home.")
# v28.1: a thin concrete strip along a new bed, twice on one yard. Nobody asked for it, and it isn't in the cost.
NO_STRIP = ("Where a bed meets the lawn there is only a clean cut edge: no strip, curb, border or walkway of concrete, stone or pavers "
            "along the bed.")
# v23.1: a bare gravel strip or a path to nowhere in the curb strip reads as unfinished.
CURB_RULE = ("If the planting strip between the sidewalk and the curb changes, keep it at its current width and "
             "fill it with low plants in mulch; never a path, bare gravel or an empty strip there. Nothing in it is "
             "taller than 18 inches: no shrubs or new trees, so the sidewalk, the walk and the beds behind it stay in "
             "full view.")
PLANT_THE_STRIP = ("The planting strip between the sidewalk and the curb, on both sides of the driveway: repeat two of the "
                   "low plants from the beds in drifts along its whole length, under 18 inches tall, in the same mulch.")
# v26: four backyards came out as front yards, with a path to the door and a bed on each side of it.
BACK_RULE = ("This is a private backyard. Arrange it as a place to be "
             "outside, around an open middle, with the planting along the fences and edges. The open middle is finished ground "
             "too: a small lawn, paving, or smooth raked decomposed granite. Any tree or tall shrub stands along a fence or "
             "in a corner, never in the middle or in front of a door or window. It must not look like a front yard: no walk "
             "leading from the camera to the door, and no matching flower beds on both sides of a path. Keep the way out "
             "of every door open, and the ground between the side of the house and the fence open to walk through: no bed or "
             "shrub across it. The patio, steps and every other paved surface that is already there stay "
             "bare, at their full size and in full view: no bed, plant or rock on them, and beside or in front of them only "
             "plants under 12 inches tall. Taller plants stand along the fences, where they hide no paving. The two sides are "
             "not mirror images. Only low plants near an AC unit or electrical box, never a tree or shrub in front of one.")
# v28 (ADR-0043): what garden designers and extension services say about living space. The everyday table belongs by the door;
# something farther out gives people a reason to walk into the yard. A second place to sit needs room and is only drawn (and
# priced) when it was asked for. ROOMY is our own number: 10 by 10 ft for four chairs is a third of it.
ROOMY = 300
# The site asks for a photo from the back door, and those show no house: both views have to work.
BACK_VIEWS = {
    "to_house": "The photo looks from the yard toward the back of the house, so the far end of the yard is the front of the picture.",
    "from_house": "The photo looks out from the house, so the far end of the yard is at the back of the picture. No house of this "
                  "home is visible, or only its edge: draw none.",
}
BACK_REACH = ("Give people a reason to walk out into the yard instead of stopping at the door: the focal point stands well away from "
              "the house, to one side along a fence or in a corner, seen from the back door, and the open middle leads to it. Which "
              "end is far depends on the photo. When it shows the back wall of the house, that wall is the near end, and the ground "
              "beside it or beside the patio is not far: the far end is the front of the picture, at its left or right edge, and the back "
              "fence is behind the camera, so never name it. Keep things low there, so the house and the patio are seen behind them. When "
              "it shows no house, the far end is at the back of the picture.")
BACK_SEAT_FAR = ("Seating was asked for. A patio or deck by the back door that is big enough for a table is the everyday dining spot and "
                 "stays as it is; the new seating is then a second, smaller spot farther out, about 10 by 10 ft, beside the focal "
                 "point and along a fence, reached over the open middle or by the path if one was asked for. At least 6 ft "
                 "of lawn or open ground lies between it and the patio, so the two never touch: say so in the zone and in the picture. With no such patio, or only a small landing, the new patio goes right outside the back "
                 "door. Draw one new seating area, never two.")
BACK_SEAT_NEAR = ("Seating was asked for. This yard is small, so it gets one good place to sit, not two: use the patio that is there, or "
                  "put the new one right outside the back door.")
BACK_FIRE = "The fire pit is the place to walk to, out in the yard, away from the house, the fences and any tree."
BACK_SHADE = ("Summers here are very hot. If the plan has a new tree that loses its leaves in winter, stand it where it shades the place "
              "to sit, but not over a fire pit.")
BACK_PLAY = "The open play area is flat, soft ground in plain view of the back door and windows, with nothing tall in between."
BACK_LIVING = {
    "patio_seating": "The place to sit has a simple table and chairs, empty of people, and stands where the design above puts it.",
    "fire_pit": "The fire pit has its own sitting area with a few simple chairs, away from the house and the fences.",
}


def back_lines(prefs):
    """How a back yard's living space is laid out, for the planner."""
    if path_kind(prefs) != "back":
        return []
    features = prefs.get("features") or []
    lines = [BACK_REACH]
    if "patio_seating" in features:
        lines.append(BACK_SEAT_FAR if int(prefs.get("sqft") or 0) >= ROOMY else BACK_SEAT_NEAR)
    if "fire_pit" in features:
        lines.append(BACK_FIRE)
    if {"patio_seating", "fire_pit"} & set(features):
        lines.append(BACK_SHADE)
    else:
        lines.append("Add no furniture, patio or new path for it" + (" beyond the path that was asked for" if "path_walkway" in features else "")
                     + ": the homeowner didn't ask for seating.")
    if "kids_play" in (prefs.get("uses") or []):
        lines.append(BACK_PLAY)
    return lines


# v26.1: the reviewer failed a back yard for the table and chairs that come with a patio. It is told what each
# feature looks like, not only its name on the form.
FEATURE_OBJECTS = {
    "patio_seating": "a paved patio with its table, chairs or benches",
    "fire_pit": "a fire pit with its chairs or benches",
    "lighting": "landscape and path lights",
    "vegetable_beds": "raised wooden vegetable beds",
    "seat_walls": "low stone seat walls",
    "fountain": "a stone fountain",
}


# v28.3 (ADR-0047): a fire pit and a patio were in the plan and the cost, and not in the picture. These can be seen in one, so
# they are looked for. Path lights are too small to rule out, artificial turf looks like lawn, drip lines are under the mulch.
SEEN_FEATURES = {                    # the words of the open question (worker.look) that count as the feature
    "fire_pit": ("fire pit",),
    "patio_seating": ("patio or sitting area", "chairs, bench or table"),
    "vegetable_beds": ("raised wooden beds",),
    "seat_walls": ("low stone wall",),
    "fountain": ("fountain, or a rock or bowl with running water",),
}
LEFT_OUT_WORDS = {
    "fire_pit": ("fire pit", r"\bfire ?(?:pits?|bowls?|rings?)\b"),
    "patio_seating": ("patio or seating", r"\b(?:patios?|seating|sitting (?:area|spot)s?)\b"),
    "vegetable_beds": ("vegetable beds", r"\b(?:raised|vegetable|planter) (?:\w+ )?(?:beds?|box(?:es)?)\b"),
    "seat_walls": ("stone seat walls", r"\b(?:seat(?:ing)?|sitting|stone|low|curved) (?:\w+ )?walls?\b"),
    "fountain": ("fountain", r"\b(?:fountains?|water features?)\b"),
    "shade_tree": ("shade tree", None),                                    # trees.optional marks it in the plan
}


# v29: the first plans priced walls that no area of the plan mentioned. What the plan says when the planner says nothing.
FEATURE_ZONES = {
    "seat_walls": ("Stone seat walls", "Two low stone walls to sit on, inside the beds and clear of the walks: each about 12 feet long and 18 inches high, "
                                       "with a flat stone cap and low plants in front."),
    "fountain": ("Fountain", "One stone garden fountain, 3 to 4 feet high, as the focal point in a bed, clear of the doors, the walks, the driveway and the plants that stay. It "
                             "needs an outdoor outlet for the pump."),
}


# v29.6 (ADR-0063): two 12 ft walls and a 4 ft fountain in a 160 sq ft yard were drawn on the walk to the door, in every drawing. The form
# doesn't suggest walls below the same size (design.js).
SMALL_YARD = 300
SMALL_SIZES = {
    "seat_walls": ("one low stone wall to sit on, about 8 feet long and 18 inches high with a flat stone cap, fully inside a bed and clear of the driveway "
                   "and the walks, with only low plants in front of it",
                   "One low stone wall to sit on, inside a bed and clear of the walks: about 8 feet long and 18 inches high, with a flat stone cap and low "
                   "plants in front."),
    "fountain": ("one small stone garden fountain with running water, about 2 feet high and 2 feet wide, in a bed and clear of every door, walk, the driveway "
                 "and the plants that stay",
                 "One small stone garden fountain, about 2 feet high and 2 feet wide, in a bed, clear of the doors, the walks, the driveway and the plants that "
                 "stay. It needs an outdoor outlet for the pump."),
}


def small_yard(prefs):
    return 0 < int(prefs.get("sqft") or 0) < SMALL_YARD


def feature_prompt(feature, prefs):
    """How the drawing is told about a feature, at a size that fits the yard."""
    return SMALL_SIZES[feature][0] if feature in SMALL_SIZES and small_yard(prefs) else FEATURES[feature]["prompt"]


def feature_zones(prefs):
    """The areas of the plan for the walls and the fountain that were asked for, at a size that fits the yard."""
    return {f: (where, SMALL_SIZES[f][1] if small_yard(prefs) else design) for f, (where, design) in FEATURE_ZONES.items()
            if f in (prefs.get("features") or [])}


def feature_sizes(prefs):
    """The planner's line for them: without it one plan had a single 8 ft wall and a 12 inch fountain, and the picture two walls and a big one."""
    return [f"{where}, in one of the zones: {design}" for where, design in feature_zones(prefs).values()]


NAMED = {
    "seat_walls": r"(?:seat(?:ing)?|sitting|low|curved) (?:\w+ )?walls?|stone walls?(?! of)",
    "fountain": r"fountains?|water ?falls?|water features?|bubbling (?:rocks?|boulders?)|(?:water|rock) (?:bowl|basin)s?",
}
NOT_THERE = re.compile(r"^\W*(?:no|not|missing|without)\b", re.IGNORECASE)


def features_named(names, prefs):
    """Those of them that the reviewer named among the objects it saw (v29)."""
    said = [PLACE.sub("", str(n)) for n in names if not NOT_THERE.search(str(n))]
    return [f for f in FEATURE_ZONES if f in (prefs.get("features") or [])
            and any(re.search(rf"\b(?:{NAMED[f]})\b", n, re.IGNORECASE) for n in said)]


def with_feature_zones(plan, prefs):
    """The plan with an area for each of these features that was asked for (v29)."""
    zones, said = list(plan.get("zones") or []), " ".join(str(z.get("design")) for z in plan.get("zones") or [] if isinstance(z, dict))
    for f, (where, design) in feature_zones(prefs).items():
        if not re.search(LEFT_OUT_WORDS[f][1], said, re.IGNORECASE):
            zones.append({"where": where, "design": design})
    return {**plan, "zones": zones}


def left_out_words(features):
    names = [LEFT_OUT_WORDS[f][0] for f in features if f in LEFT_OUT_WORDS]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _list_without(text, has):
    """The items of a list that don't name it. Nothing when too little is left to be a list."""
    kept = [re.sub(r"^and\s+", "", p) for p in re.split(r",\s+", text) if not has.search(p)]
    return kept if len(kept) > 1 and not re.match(r"(?:which|that|with|where|while|so)\b", kept[0], re.IGNORECASE) else []


COUNTED = re.compile(r"\b\d+ (?!(?:feet|foot|ft|inch|inches|in|sq|gallon|gallons|to|or|by)\b)[A-Za-z][A-Za-z' -]*?(?=\s*\(|[,;.]|\s+(?:and|in|with|around|at|on|for|spaced|as|to|along|near|beside)\b|$)")


def without_features(plan, features):
    """The plan of a picture that never got these features: each place that names one says so, and nobody is told to buy it."""
    words = [LEFT_OUT_WORDS[f][1] for f in features if LEFT_OUT_WORDS.get(f, (0, None))[1]]
    names = left_out_words(features)
    if not names:
        return plan
    out = {**plan, "design_summary": f"The picture and the cost leave out the {names}. " + str(plan.get("design_summary") or "")}
    if words:
        has = re.compile("|".join(words), re.IGNORECASE)

        def rest(text):
            """The text without what names it (v29.5): "without the fountain. Stone fountain as focal point" said both. Of a long sentence
            only that part goes, because a bed's whole plant list can be one sentence."""
            out = []
            for sentence in re.split(r"(?<=[.!])\s+", str(text or "")):
                if has.search(sentence):
                    planted = [p for p in COUNTED.findall(sentence) if not has.search(p)]
                    parts = [p for p in re.split(r"(?<=;)\s+", sentence)]
                    parts = [p if not has.search(p) else ", ".join(_list_without(p, has)) for p in parts]
                    sentence = " ".join(p for p in parts if p).strip(" ;,")
                    sentence = re.sub(r"^then\s+", "", sentence, flags=re.IGNORECASE)
                    if not sentence and planted:           # the plants around it stay: the shopping list has them
                        sentence = "Plant " + (", ".join(planted[:-1]) + " and " + planted[-1] if len(planted) > 1 else planted[0])
                    sentence = sentence[:1].upper() + sentence[1:] + ("" if not sentence or sentence[-1] in ".!" else ".")
                out.append(sentence)
            return " ".join(s for s in out if s).strip()
        out["design_summary"] = f"The picture and the cost leave out the {names}. {rest(plan.get('design_summary'))}".strip()
        if plan.get("phasing"):
            out["phasing"] = rest(plan["phasing"])
        out["materials"] = [m for m in plan.get("materials") or [] if not has.search(str(m))] \
            if isinstance(plan.get("materials"), list) else plan.get("materials")
        out["zones"] = [{**z, "design": f"The picture shows this area without the {names}. {rest(z['design'])}".strip()}
                        if isinstance(z, dict) and has.search(str(z.get("design"))) else z for z in plan.get("zones") or []]
    return out


def asked_objects(prefs):
    """What the homeowner asked for that the review would otherwise call an added object."""
    return [FEATURE_OBJECTS.get(f, FEATURES[f]["label"]) for f in prefs.get("features") or [] if f in FEATURES] \
        + sorted(unasked_objects(prefs)[1])


# v26.2: told in words, the reviewer still failed a back yard for its chairs ("not requested, but acceptable").
# Now it only names what was added, and this decides: what each feature brings with it is fine.
FEATURE_WORDS = {
    "patio_seating": (r"tables?|chairs?|bench(?:es)?|stools?|sofas?|loungers?|cushions?|umbrellas?|rugs?|furniture|"
                      r"seat(?:s|ing)?|dining|patio"),
    "fire_pit": r"fire ?(?:pits?|bowls?)|chairs?|bench(?:es)?|stools?|seat(?:s|ing)?|furniture",
    "lighting": r"lights?|lighting|lamps?|lanterns?|uplights?|spotlights?|bollards?|fixtures?",
    "vegetable_beds": r"raised beds?|vegetable beds?|garden beds?|planters?|planter box(?:es)?",
    "seat_walls": r"(?:seat(?:ing)?|sitting|stone|low|curved|retaining|garden|masonry) (?:\w+ )?walls?",
    "fountain": r"fountains?|water features?|basins?|urns?",
    "synthetic_turf": r"turf",
}
LANDSCAPING = re.compile(r"\b(?:plants?|planting|perennials?|shrubs?|trees?|grass(?:es)?|flowers?|groundcovers?|boulders?|rocks?|stones?|"
                         r"pebbles?|gravel|granite|mulch|edging|pavers?|paving|paths?|pathways?|walks?|walkways?|lawn|turf|succulents?|agaves?|"
                         r"(?:planting|garden|flower|mulch|mulched|creek) beds?|dry creeks?|(?:stone|rock) slabs?)"
                         r"(?:\s+(?:strips?|surfaces?|borders?|hardscape))?$", re.IGNORECASE)


# "path light by the lawn" is a light: what comes after these words is only where it stands. v26.7: "granite path from the
# sidewalk to the porch" counted as an object, and the second drawing took the path out.
PLACE = re.compile(r"\s+(?:by|on|in|near|at|next|beside|along|against|under|behind|around|across|between|in front|from|to|toward|"
                   r"leading|running|scattered|multiple|through|throughout|connecting|with (?:\w+ ){0,2}edging)\b.*$",
                   re.IGNORECASE)


def truly_added(names, prefs, plan=None):
    """The added objects that are neither landscaping nor part of something the homeowner asked for."""
    words = [FEATURE_WORDS[f] for f in prefs.get("features") or [] if f in FEATURE_WORDS]
    words += [re.escape(w) + r"\w*" for w in unasked_objects(prefs)[1]]
    if re.search(r"\b(?:slabs?|creek)\b", str((plan or {}).get("picture")) + str((plan or {}).get("zones")), re.IGNORECASE):
        words.append(r"bridges?|culverts?|footbridges?")     # v27: what the reviewer called the flat stone over a planned dry creek
    fine = re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE) if words else None
    out = []
    for name in names:
        full = re.sub(r"\(.*?\)", "", str(name)).strip(" .")
        plain = PLACE.sub("", full)
        if plain and plain.lower() not in ("none", "n/a", "no") and not LANDSCAPING.search(plain) \
                and not (fine and fine.search(plain)):
            out.append(full[:60])
    return out


PLANNED_PAVING = re.compile(r"\bpavers?\b|\bstepping[- ]?stones?\b|\bflagstones?\b|\bpaving\b", re.IGNORECASE)
NO_NEW_PAVING = ("The paving is exactly the paving in the photo: every walk starts and ends where it does now. Add no new walk, "
                 "path, patio or concrete.")


def may_add_paving(prefs, plan=None):
    """True when the homeowner asked for a path or a patio, or the plan (and so its materials) has pavers in it, and
    always outside a front yard, where a finished middle or a side path can be paved. v26.3: two designs gained a concrete walk to the sidewalk that nobody asked for or priced."""
    if prefs.get("side_walk"):                 # v27: a side yard that has its walk already
        return bool({"path_walkway", "patio_seating"} & set(prefs.get("features") or []))
    planned = " ".join(str(z.get("design")) for z in (plan or {}).get("zones") or [] if isinstance(z, dict))
    return bool({"path_walkway", "patio_seating"} & set(prefs.get("features") or []) or PLANNED_PAVING.search(planned)
                or path_kind(prefs) != "front")


# v26.4: "Replace part of it" is the form's default, and the first live design took out the whole lawn. The cost counts
# half of it (estimate.LAWN_SHARE), so the planner, the picture and the checks now say the same.
LAWN_STAYS = {
    "replace_part": "About half of today's lawn stays: healthy, green, mowed grass in one simple shape with a clean edge. The new "
                    "beds take the other half. The lawn that stays is clearly visible in the picture, without brown, bare or patchy spots.",
    "keep": "Today's lawn stays at its full size, healthy, green and mowed, without brown, bare or patchy spots, with a clean edge. Only the beds beside it change.",
}
# "Established lawn" and "Front lawn (green)", not "Oak tree on the lawn".
LAWN_NAME = re.compile(r"^(?:(?!on\b|in\b|by\b|near\b|beside\b|around\b)[\w'-]+\s+){0,4}(?:lawn|turf)(?: areas?)?\s*(?:\(.*\))?$",
                       re.IGNORECASE)


def rough_reason(prefs):
    """Why this design may not be accurate, for the pages and the emails, or "" (ADR-0070, ADR-0071)."""
    return ("the photo doesn't look like a home yard" if prefs.get("not_home") else
            "the photo shows little ground to plant" if prefs.get("highlighted") else "")


def lawn_line(prefs):
    """What stays of the lawn, for the planner and the image model. "" when all of it goes or there is none."""
    return "" if "synthetic_turf" in (prefs.get("features") or []) else LAWN_STAYS.get(prefs.get("lawn"), "")


def without_lawn(names):
    """The keep list without the lawn: the lawn has its own question, and "Established lawn, keep as it is" next to
    "replace part of it" can't both be done."""
    return [n for n in names or [] if not LAWN_NAME.search(str(n))]


TREE_NAME = re.compile(r"\b(?:trees?|oaks?|pines?|palms?|conifers?|cypress(?:es)?|cedars?|redwoods?|maples?)\b", re.IGNORECASE)
ELSEWHERE = re.compile(r"\b(?:background|beyond|behind|over the fence|neighbou?r\w*|next[- ]door|distan(?:t|ce))\b", re.IGNORECASE)


def on_this_lot(names):
    """The keep list without trees that are named as standing somewhere else ("Mature trees in background", ADR-0051)."""
    return [n for n in names or [] if not (TREE_NAME.search(str(n)) and ELSEWHERE.search(str(n)))]


def tree_seen(name, plants):
    """Whether the photo's outlines have a tree where this one is said to be. plants: [{"label", "points"}], 0-1000 across."""
    def middle(p):
        xs = [x for x, _y in p.get("points") or []]
        return (min(xs) + max(xs)) / 2 if xs else 500
    side = {w.lower() for w in re.findall(r"\b(?:left|right)\b", str(name), re.IGNORECASE)}
    found = [middle(p) for p in plants or [] if TREE_NAME.search(str(p.get("label") or ""))]
    if len(side) == 1:
        found = [x for x in found if (x < 600 if side == {"left"} else x > 400)]
    return bool(found)


LOOSE = re.compile(r"\bdecomposed granite\b|\bgravel\b|\bcrushed\b|\bbark\b|\bmulch\b", re.IGNORECASE)
SOLID = re.compile(r"\bpavers?\b|\bflagstones?\b|\bstepping[- ]?stones?\b|\bconcrete\b|\bbricks?\b|\bslabs?\b", re.IGNORECASE)


def new_path(prefs, plan):
    """The path the homeowner asked for, in the plan's own words: material, width, where it runs. "" when there is none."""
    if "path_walkway" not in (prefs.get("features") or []):
        return ""
    said = " ".join(str((plan or {}).get("new_path") or "").split()).strip(" .")
    if LOOSE.search(said) or SOLID.search(said):
        return said[:220]
    for z in (plan or {}).get("zones") or []:
        design = " ".join(str(z.get("design") if isinstance(z, dict) else "").split())
        first = re.split(r"(?<=[.;])\s+", design)[0].strip(" .;")
        if re.search(r"\b(?:path|walk|walkway)\b", first, re.IGNORECASE) and (LOOSE.search(first) or SOLID.search(first)):
            return first[:220]
    return ""


def loose_path(prefs, plan):
    """That path when it is gravel or decomposed granite, so smooth concrete in the picture is the wrong material."""
    path = new_path(prefs, plan)
    return path if path and LOOSE.search(path) and not SOLID.search(path) \
        and "patio_seating" not in (prefs.get("features") or []) and path_kind(prefs) == "front" else ""


def all_new_ground(prefs):
    """True when the old ground should be gone: no lawn is kept, and it isn't a refresh or a side path."""
    return (prefs.get("lawn") in ("replace_all", "no_lawn") and prefs.get("change") != "refresh"
            and path_kind(prefs) not in SIDE_AREAS)


# v23.1: Gemini sometimes adds equipment or structures (one design gained a utility box and a post).
# v24.4: path lights are no longer allowed by default: unasked, they read as clutter (ADR-0029).
ADD_ONLY_LANDSCAPING = ("Add only landscaping: plants, mulch, rock, boulders, edging, paths and the features asked "
                        "for here. Add no lights unless lighting is one of those features, and no structures, "
                        "equipment, posts, boxes, mailboxes, signs, fences, walls or furniture that are not already "
                        "in the photo.")


# v25: objects the picture may not add unless the homeowner asked. The plan used to suggest some of
# them (arbors, birdbaths, seat walls) as focal points, and the review then failed the design for them.
SEATS = r"bench(?:es)?|garden seats?"
SEAT_WALLS = r"seat(?:ing)?[- ](?:walls?|ledges?)"          # v29: a feature of their own, as is a fountain
FOUNTAINS = r"fountains?|water features?"
LIGHTS = (r"(?:path|landscape|bollard|solar|low[- ]voltage)[- ]?light(?:s|ing)?|uplight(?:s|ing)?|spotlights?|"
          r"lanterns?|light fixtures?")
ORNAMENTS = (r"arbou?rs?|(?:metal|garden|wooden|wood|iron|steel) arch(?:es)?|archways?|trellis(?:es)?|obelisks?|tuteurs?|"
             r"pergolas?|gazebos?|bird ?baths?|bird ?houses?|bird ?feeders?|statues?|"
             r"sculptures?|sundials?|urns?|gnomes?|tree stakes?")


# What the picture may never gain, in the brief's own short words (v26), and the feature that allows it.
NOTHING_ELSE = (("lights", "lighting"), ("furniture", "patio_seating"), ("planters", "vegetable_beds"), ("stakes", None),
                ("fences", None), ("walls", "seat_walls"), ("arbors", None), ("birdbaths", None), ("sheds", None), ("boxes", None),
                ("signs", None), ("people", None), ("animals", None), ("cars", None), ("text", None), ("logos", None))


def nothing_else(prefs):
    """The brief's line on what not to add, without anything this homeowner asked for."""
    features, wanted = set(prefs.get("features") or []), unasked_objects(prefs)[1]
    if "fire_pit" in features:
        features.add("patio_seating")
    words = [w for w, feature in NOTHING_ELSE if feature not in features and _root(w) not in wanted]
    return "Add no " + ", ".join(words[:-1]) + " or " + words[-1] + "."


def _root(word):
    return re.sub(r"(?:(?<=ch)es|(?<=s)es|s)$", "", word.lower())


def unasked_objects(prefs):
    """Objects the design may not add: (pattern, words the homeowner's own note asks for)."""
    features, notes = prefs.get("features") or [], str(prefs.get("notes") or "").lower()
    words = [ORNAMENTS]
    if "patio_seating" not in features and "fire_pit" not in features:
        words.append(SEATS)
    if not {"seat_walls", "patio_seating", "fire_pit"} & set(features):
        words.append(SEAT_WALLS)
    if "fountain" not in features:
        words.append(FOUNTAINS)
    if "lighting" not in features:
        words.append(LIGHTS)
    pattern = re.compile(r"\b(?:" + "|".join(words) + r")\b", re.IGNORECASE)
    # Something the homeowner's own note asks for is fine ("a birdbath by the roses"), unless the
    # note says not to ("no birdbath").
    wanted = {_root(m.group(0)) for m in pattern.finditer(notes)
              if not re.search(r"\b(?:no|not|without|don't|avoid|remove)\b[^.;,]{0,20}$", notes[:m.start()])}
    return pattern, wanted


def mentions_unasked(text, prefs):
    """True when the text names an object the homeowner didn't ask for."""
    pattern, wanted = unasked_objects(prefs)
    return any(_root(m.group(0)) not in wanted for m in pattern.finditer(str(text)))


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
    if form.get("area") in SIDE_AREAS:
        allowed_keep |= set(SIDE_KEEP)
    if not isinstance(keep, list) or len(keep) > 10 or any(str(k) not in allowed_keep for k in keep):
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
    if prefs["area"] == "other":
        name = " ".join(str(form.get("areaLabel", "")).split())[:40]
        if len(name) < 2:
            raise InvalidPrefs("area_label")
        prefs["area_label"] = name
    if prefs["area"] in SIDE_AREAS:
        prefs["side_use"] = _one(form, "sideUse", SIDE_USES, "path")
        if prefs["side_use"] == "dog" and "pet_toxic" not in prefs["avoid"]:
            prefs["avoid"] = prefs["avoid"] + ["pet_toxic"]
    prefs["labels"] = labels(prefs)
    return prefs


def labels(p):
    out = {
        "area": p.get("area_label") or AREAS[p["area"]],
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
    if p.get("side_use"):
        out["side_use"] = SIDE_USES[p["side_use"]]["label"]
    return out


def describe(p):
    """Plain-language summary of the preferences, for the planning model and emails."""
    lab = p["labels"]
    seen = f" ({PHOTO_SHOWS[p['photo_area']]})" if p.get("area") == "other" and p.get("photo_area") in PHOTO_SHOWS else ""
    lines = [
        f"Area: {lab['area']}{seen}, about {p['sqft']} sq ft",
        f"Style: {lab['style']}",
        f"Budget: {lab['budget']}",
        f"Lawn: {lab['lawn']}",
        f"Sun: {lab['sun']}",
        f"Upkeep: {lab['upkeep']}",
        f"How much change: {lab['change']}",
    ]
    if lab.get("side_use"):
        lines.append(f"Side yard use: {lab['side_use']}")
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
