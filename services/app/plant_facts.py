"""What a plan says about a plant, held against our checked list (v29.1, ADR-0056).

The planner wrote that Santa Barbara daisy has yellow flowers and is a California native. It is white to pink, and from Mexico. Here
the facts come from plants.psv: a reason that contradicts it is replaced by what the list says. Nothing is asked of a model. A plant
that isn't on the list, or a claim the list can't settle ("deer leave it alone"), stays as it was written.
"""
import re
from functools import lru_cache

import plants as plant_list

COLOURS = {
    "yellow": "yellow", "gold": "yellow", "golden": "yellow", "chartreuse": "green", "orange": "orange", "coral": "orange", "apricot": "orange",
    "red": "red", "scarlet": "red", "crimson": "red", "cherry": "red", "maroon": "red", "burgundy": "red", "pink": "pink", "rose": "pink", "rosy": "pink",
    "magenta": "pink", "fuchsia": "pink", "purple": "purple", "violet": "purple", "lavender": "purple", "lilac": "purple", "mauve": "purple",
    "blue": "blue", "indigo": "blue", "white": "white", "cream": "white", "creamy": "white",
}
# Two people can name the same flower either way.
NEAR = {frozenset(x) for x in (("yellow", "orange"), ("yellow", "green"), ("orange", "red"), ("red", "pink"), ("pink", "purple"), ("purple", "blue"),
                               ("orange", "pink"), ("white", "green"))}
_COLOUR = r"(?:" + "|".join(COLOURS) + r")"
_COLOURS = rf"{_COLOUR}(?:(?:\s*(?:,|/|-|and|or|to|with)\s*)+{_COLOUR})*"
_FLOWER = r"(?:flowers?|blooms?|blossoms?|daisies|flowering|blooming|spikes?|plumes)"
FLOWER_COLOUR = re.compile(rf"\b({_COLOURS})\b(?:[- ](?!leaves|foliage|mounds?|rosettes?)[\w-]+){{0,2}}?[- ]{_FLOWER}\b", re.IGNORECASE)
BLOOMS_IN = re.compile(rf"\b(?:blooms?|flowers?|flowering|blooming) (?:in )?({_COLOURS})\b(?! (?:leaves|foliage))", re.IGNORECASE)
CALIFORNIA_NATIVE = re.compile(r"\b(?:california|ca|sacramento|central valley|locally?)[- ]natives?\b(?! (?:bees|birds|pollinators|wildlife|insects))"
                               r"|\bnative to (?:california|sacramento|the central valley|this area)\b"
                               r"|\bnative (?:shrub|perennial|plant|tree|grass|bunchgrass|groundcover|wildflower)\b", re.IGNORECASE)
NOT_NATIVE = re.compile(r"\b(?:not|non|isn't)[- ](?:a )?(?:california )?native", re.IGNORECASE)
SEASONS = {"spring": (3, 4, 5), "summer": (6, 7, 8), "fall": (9, 10, 11), "autumn": (9, 10, 11), "winter": (12, 1, 2)}
_SEASON = r"(?:spring|summer|fall|autumn|winter)"
FLOWER_SEASON = re.compile(rf"\b({_SEASON})[- ](?:\w+[- ]){{0,2}}?(?:flowers|blooms?|blossoms|color)\b"
                           rf"|\b(?:flowers|blooms?|blossoms|flowering|blooming)\b[^.;,]{{0,25}}?\b({_SEASON})\b", re.IGNORECASE)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")

# Species on our list that grow wild in California, and garden forms of them (Calflora, December 2026).
NATIVE = {
    "Western redbud", "Desert willow", "Valley oak", "Blue oak", "Coast live oak", "Interior live oak", "California buckeye", "Catalina cherry",
    "Western sycamore", "Coast redwood", "Howard McMinn manzanita", "Sunset manzanita", "John Dourley manzanita", "Pacific Mist manzanita",
    "Emerald Carpet manzanita", "Ray Hartman ceanothus", "Concha ceanothus", "Julia Phelps ceanothus", "Dark Star ceanothus", "Yankee Point ceanothus",
    "Valley Violet ceanothus", "Toyon", "Coffeeberry", "Cleveland sage", "Black sage", "White sage", "California buckwheat", "St. Catherine's lace",
    "Red buckwheat", "Sulfur buckwheat", "Bush anemone", "Western spicebush", "Flannel bush", "Pigeon Point coyote brush", "Oregon grape",
    "Golden currant", "Pink flowering currant", "Evergreen currant", "Bladderpod", "Matilija poppy", "Sticky monkeyflower", "Chalk dudleya",
    "California fuchsia", "Common yarrow", "Margarita BOP penstemon", "Seaside daisy", "California aster", "Goldenrod", "Silver bush lupine",
    "Hummingbird sage", "Bee's Bliss sage", "Douglas iris", "Pacific Coast iris", "Island alum root", "Blue-eyed grass", "California poppy",
    "Silver carpet aster", "Deer grass", "California fescue", "Purple needlegrass", "Canyon Prince wild rye", "Dune sedge", "Western sword fern",
    "California wild grape", "Dutchman's pipe",
}
# Hybrids, garden forms and edge cases: we don't say either way.
UNSURE = {"Arizona cypress", "Modesto ash", "De La Mina verbena", "Blue grama", "Little bluestem", "Desert Museum palo verde", "Coral bells",
          "Hybrid tea rose", "Century plant", "Marina strawberry tree", "UC Verde buffalo grass", "Kurapia", "Berkeley sedge", "Juniper"}


@lru_cache(maxsize=1)
def _known():
    names = {}
    for p in plant_list.catalog():
        for text in {plant_list._key(t) for t in (p["name"], p["botanical"], *p["aka"])}:
            names.setdefault(text, set()).add(p["id"])
        names[plant_list._key(p["name"])] = {p["id"]}
    return names


def listed(text):
    """The one plant on our list with that name, or None. "Lavender" is several plants, so it has no color here."""
    text = str(text or "")
    for name in (text, re.sub(r"\(.*?\)", " ", text), *re.findall(r"\((.*?)\)", text)):
        ids = _known().get(plant_list._key(name))
        if ids and len(ids) == 1:
            return plant_list.by_id()[next(iter(ids))]
    return None


def _families(text):
    return {COLOURS[w] for w in re.findall(r"[a-z]+", str(text).lower()) if w in COLOURS}


def _colour_wrong(said, plant):
    bloom = plant.get("bloom")
    real = _families(bloom["what"]) if bloom else set()
    if not real:
        return False                                   # "many colors", or no color on the list
    return any(c not in real and not any(frozenset((c, r)) in NEAR for r in real) for c in _families(said))


def _season_wrong(text, plant):
    bloom = plant.get("bloom")
    said = [a or b for a, b in FLOWER_SEASON.findall(text)]
    if not bloom or not said:
        return False
    months = {m for s in said for m in SEASONS[s.lower()]}
    near = {(m + d - 1) % 12 + 1 for m in months for d in (-1, 0, 1)}          # a warm year is a month early
    return not any(plant_list.in_months(bloom, m) for m in near)


def native(plant):
    """True, False, or None when we don't say."""
    return True if plant["name"] in NATIVE else None if plant["name"] in UNSURE else False


def problems(text, plant):
    """What the text says that the list contradicts."""
    text, out = str(text or ""), []
    if any(_colour_wrong(m, plant) for m in FLOWER_COLOUR.findall(text) + BLOOMS_IN.findall(text)):
        out.append("color")
    if _season_wrong(text, plant):
        out.append("season")
    if native(plant) is False and CALIFORNIA_NATIVE.search(text) and not NOT_NATIVE.search(text):
        out.append("native")
    if re.search(r"\bevergreen\b", text, re.IGNORECASE) and plant.get("leaf") in ("D", "DS", "WD", "SD", "A", "AW"):
        out.append("evergreen")
    if re.search(r"\b(?:pet[- ]safe|non-?toxic|safe for (?:pets|dogs|cats))\b", text, re.IGNORECASE) and plant.get("pet") == "T":
        out.append("pets")
    if re.search(r"\b(?:very )?low[- ]water\b", text, re.IGNORECASE) and plant.get("water") in ("M", "H", "NA"):
        out.append("water")
    return out


def sentence(plant):
    """What we do know, in a few plain words."""
    bloom = plant.get("bloom")
    if bloom and plant.get("type") != "lawn":
        a, b = MONTHS[bloom["from"] - 1], MONTHS[bloom["to"] - 1]
        text = plant_list.flower_text(bloom["what"]) + (f" from {a} to {b}" if a != b else f" in {a}")
    else:
        text = re.sub(r"^(.*?)(?= with |$)", r"\1 leaves", plant.get("foliage") or "green", count=1)
    return text[:1].upper() + text[1:] + ("; a California native" if native(plant) else "")


def corrected(plants):
    """(those plants with a reason that agrees with the list, how many were changed)."""
    out, changed = [], 0
    for p in plants or []:
        plant = listed(p.get("name")) if isinstance(p, dict) else None
        if plant and p.get("why") and problems(p["why"], plant):
            p, changed = {**p, "why": sentence(plant)}, changed + 1
        out.append(p)
    return out, changed


def without_wrong_colours(text, plants):
    """The same for "yellow Santa Barbara daisy" and "Santa Barbara daisy with yellow blooms" in the plan's own text."""
    text = str(text or "")
    for p in plants or []:
        plant = listed(p.get("name")) if isinstance(p, dict) else None
        if not plant:
            continue
        name = re.escape(plant["name"])
        text = re.sub(rf"\b({_COLOURS})[- ](?:(?:flowering|blooming)[- ])?({name})\b",
                      lambda m, q=plant: m.group(2) if _colour_wrong(m.group(1), q) else m.group(0), text, flags=re.IGNORECASE)
        text = re.sub(rf"\b({name})((?: \([^)]*\))?) with ({_COLOURS}) {_FLOWER}\b",
                      lambda m, q=plant: m.group(1) + m.group(2) if _colour_wrong(m.group(3), q) else m.group(0), text, flags=re.IGNORECASE)
    return text


def for_palette(palette):
    """The planner's line with the flowers of a style's plants, so the picture and the plan start from the right colors."""
    lines = []
    for piece in re.split(r"[,;]", str(palette)):
        words = set(plant_list._key(piece).split())
        fits = [p for p in plant_list.catalog() if set(plant_list._key(p["name"]).split()) <= words]
        best = max(fits, key=lambda p: len(p["name"]), default=None)
        if best and best.get("bloom") and best.get("type") != "lawn":
            lines.append(f"{best['name']}: {plant_list.flower_text(best['bloom']['what'])}" + ("" if native(best) is not False else ", not a California native"))
    return ("Checked facts about these plants: " + "; ".join(dict.fromkeys(lines)) + ". Never give a plant another flower color, and call a plant a "
            "California native only when you are certain.") if lines else ""

LEAF = (("gray", ("silver", "gray", "woolly", "white")), ("blue", ("blue", "steel")), ("red", ("burgundy", "purple", "red ", "bronze")), ("dark", ("dark", "glossy")))
SPIKES = ("spike", "whorl", "candle", "torch", "trumpet", "brush", "plume")


def _kin(name):
    """For the drawing only: a plant on our list of the same kind, "Lavender 'Provence'" like our lavenders, when all of that name are of one type."""
    for word in re.findall(r"[a-z]{5,}", re.sub(r"['’‘][^'’‘]*['’‘]|\(.*?\)", " ", str(name).lower())):
        kin = [p for p in plant_list.catalog() if word in [w for n in (p["name"], *p["aka"]) for w in plant_list._key(n).split()]]
        if kin and (word not in COLOURS or word == "lavender") and len({p["type"] for p in kin}) == 1 and not ("dwarf" in str(name).lower() and kin[0]["type"] == "tree"):
            return kin[0]
    return None


def drawing(name):
    """How the printable plan shows a plant (ADR-0061, 0068): its id for the photo, and kind, leaf and flower color and flowering months from our list. {} when it isn't on it."""
    plant = listed(name) or _kin(name)
    if not plant:
        return {}
    foliage, bloom = (plant.get("foliage") or "").lower(), plant.get("bloom") if plant.get("type") != "lawn" else None
    look = {"id": plant["id"], "kind": plant["type"], "height": plant["height"], "leaf": next((key for key, words in LEAF if any(w in foliage + " " for w in words)), "green")}
    if bloom:
        named = [COLOURS[w] for w in re.findall(r"[a-z]+", bloom["what"].lower()) if w in COLOURS]
        a, b = MONTHS[bloom["from"] - 1], MONTHS[bloom["to"] - 1]
        look.update({"flower": named[0] if named else "tan" if plant["type"] == "grass" else "pink" if "many" in bloom["what"] else "white",
                     "spike": any(w in bloom["what"].lower() for w in SPIKES), "months": a if a == b else f"{a} to {b}"})
    return look
