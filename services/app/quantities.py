"""How many plants to buy, worked out from the size of the beds (ADR-0057).

The text model used to pick the numbers. It likes groups of 5 to 9, whatever the yard: in nine saved designs the plants would cover
12% to 106% of the yard when full grown. Now the model only says which plants there are more of, and code sets the numbers so that
together, at full width, they fill the beds. The shopping list, the City's coverage worksheet and the mulch all use the same beds.
Every number that is our own choice is in this file.
"""
import math
import re

import estimate
import plant_facts
import plants as plant_list
from options import CHANGE

# Share of the beds under leaves when the plants are full grown. Plants set their full width apart in rows cover 79%, so 70% leaves
# some room at the edges. The City asks for 60% of the converted lawn.
FILL = 0.70

# Ground that a feature takes away from the beds, in sq ft: planning guesses, like the costs in estimate.py.
FEATURE_SQFT = {"patio_seating": 150, "path_walkway": 100, "vegetable_beds": 64, "fire_pit": 100, "seat_walls": 36, "fountain": 16,
                "synthetic_turf": 200}
MAX_FEATURE_SHARE = 0.5          # features never take more than half of the ground

BY_HAND = {"tree", "vine", "lawn"}      # one tree doesn't become five because the yard is large
ACCENT = {"succulent"}           # an agave is there to stand out: a large yard gets more of the plants around it instead
ACCENT_SQFT = 100                # at most one of an accent plant per this much bed, or as many as the plan has
MOST = 500                       # of one plant
MULCH = re.compile(r"\bmulch\b", re.IGNORECASE)
DEPTH = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-\s*)?(?:in\b|inch|\")", re.IGNORECASE)


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def bed_sqft(prefs, features_out=()):
    """Ground that gets new plants: the part the estimate prices, less when much of the garden stays, without the features' own ground."""
    if not prefs.get("sqft"):
        return 0
    ground = estimate.planted_sqft(prefs) * CHANGE.get(prefs.get("change"), {}).get("cost_factor", 1)
    taken = sum(FEATURE_SQFT.get(f, 0) for f in prefs.get("features") or [] if f not in (features_out or ()))
    return int(round(ground - min(taken, ground * MAX_FEATURE_SHARE)))


def listed(plant):
    """This plant on our own list, by its name, botanical name or a nickname that only one plant has. "Manzanita" could be several."""
    keys = {plant_list._key(plant.get("name")), plant_list._key(plant.get("botanical_name"))} - {""}
    exact = next((p for p in plant_list.catalog() if keys & {plant_list._key(p["name"]), plant_list._key(p["botanical"])}), None)
    return exact or plant_facts.listed(plant.get("name")) or plant_facts.listed(plant.get("botanical_name"))


def full_width(plant, ours):
    """Feet across when full grown. The model gave a dwarf olive 1.5 ft and a westringia 2 ft, the spacing of a clipped hedge, and the list
    then asked for 27 of each (ADR-0064). For a plant that isn't on our list, half the narrowest one of the same genus is the least."""
    if ours and ours.get("width"):
        return ours["width"]
    width, genus = _num(plant.get("mature_width_ft")), plant_list._key(plant.get("botanical_name")).split(" ")[0]
    kin = [p["width"] for p in plant_list.catalog() if genus and p["width"] and p["type"] not in BY_HAND and plant_list._key(p["botanical"]).split(" ")[0] == genus]
    return max(width, min(kin) / 2) if width and kin else width


PREVIEW_TYPES = {"shrub", "perennial", "grass", "groundcover"}
GOOD_EXAMPLE = 3                  # "1 Cleveland sage, 5 ft apart" in a small yard says little: another plant of the design is the example
PREVIEW_WIDTH = (1.5, 5)          # a plant sold in a 1 gallon pot, and not dozens of tiny ones


def preview(plants, prefs, features_out=()):
    """One plant's row of the shopping list, before there is a list: free to show, and no model is asked (ADR-0059). The plants to buy
    share the beds equally here. The list keeps this row as it is when it is made, so a Pass holder finds the same number."""
    beds = bed_sqft(prefs or {}, features_out)
    known = [(p, listed(p)) for p in plants]
    sharing = [p for p, ours in known if not (ours and ours["type"] in BY_HAND | ACCENT) and not is_tree(p.get("name"))]
    best = None
    for p, ours in known:
        if beds and p in sharing and not p.get("chosen") and ours and ours["type"] in PREVIEW_TYPES and PREVIEW_WIDTH[0] <= ours["width"] <= PREVIEW_WIDTH[1]:
            each = math.pi * (ours["width"] / 2) ** 2
            row = {"name": p["name"], "quantity": min(MOST, max(1, int(round(FILL * beds / len(sharing) / each)))), "container": "1 gallon",
                   "spacing_ft": ours["width"], "bed_sqft": beds}
            if row["quantity"] >= GOOD_EXAMPLE:
                return row
            best = row if best is None or row["quantity"] > best["quantity"] else best
    return best


def planted_beds(beds, prefs, features_out=()):
    """The part of the measured beds that gets plants: the tape measured the ground; a fountain or a patio still takes its part of it."""
    taken = sum(FEATURE_SQFT.get(f, 0) for f in (prefs or {}).get("features") or [] if f != "path_walkway" and f not in (features_out or ()))
    return int(round(beds - min(taken, beds * MAX_FEATURE_SHARE)))


def sized(shop, prefs, features_out=(), beds=None, fit=None):
    """The saved list with the quantities that fill this yard's beds. Worked out each time it is shown, so it always follows the
    design's own size, and lists saved before this get it too without asking the model again. beds: measured with a tape (ADR-0062).
    fit: {place on the list: how many the planting map had room for}, which can only lower a quantity."""
    usual = bed_sqft(prefs or {}, features_out)
    beds = (planted_beds(beds, prefs, features_out) if beds else 0) or usual
    if not beds:
        return shop
    rows, fill, accents = [], [], []
    for p in shop.get("plants") or []:
        ours = listed(p)
        row = {**p, "quantity": max(1, int(_num(p.get("quantity"))))}
        width = full_width(p, ours)
        if width:
            row["mature_width_ft"] = width
        rows.append(row)
        if width and (ours or {}).get("type") not in BY_HAND and p.get("container") not in ("seed", "15 gallon", "24-inch box"):
            row["spacing_ft"] = width           # center to center: they touch when full grown
            if row.get("container") == "flat":
                row["container"] = "4-inch"     # counted as plants, not as trays
            fill.append(row)
            if ours and ours["type"] in ACCENT:
                accents.append(row)
    target = FILL * beds
    shown = shop.get("preview") or {}
    for r in [r for r in fill if r.get("name") == shown.get("name")] if len(fill) > 1 else []:
        r.update(quantity=int(shown["quantity"]), container=shown["container"])        # what the free page said (ADR-0059)
        if usual and beds != usual:                                                     # unless the homeowner measured the beds (ADR-0062)
            r["quantity"] = min(MOST, max(1, int(round(r["quantity"] * beds / usual))))
        target = max(0, target - _cover([r]))
        fill.remove(r)
        accents = [a for a in accents if a is not r]
    scale = target / _cover(fill) if fill else 1
    if len(accents) < len(fill):                # else there is nothing to put between them
        for r in accents:
            r["quantity"] = max(1, min(int(round(r["quantity"] * scale)), max(r["quantity"], beds // ACCENT_SQFT)))
            fill.remove(r)
        scale = max(0, target - _cover(accents)) / _cover(fill)
    for r in fill:
        r["quantity"] = min(MOST, max(1, int(round(r["quantity"] * scale))))
    no_room = []
    for i, r in enumerate(rows):
        n = (fit or {}).get(i)
        if n is not None and n < r["quantity"]:
            r.update(quantity=n, by_size=r["quantity"])
            if not n:
                no_room.append(r["name"])
    rows = [r for r in rows if r["quantity"]]
    return {**shop, **({"no_room": no_room} if no_room else {}), "plants": rows, "materials": materials(shop.get("materials") or [], prefs or {}, features_out, beds), "tips": tips(shop.get("tips") or [], rows),
            "bed_sqft": beds, "photo_bed_sqft": usual}


def _cover(rows):
    """Square feet under these plants when they are full grown."""
    return sum(r["quantity"] * math.pi * (r["mature_width_ft"] / 2) ** 2 for r in rows)


# Loose materials by the cubic yard. The model asked for 1.5 cubic yards of gravel for a fountain that takes 0.1 (ADR-0064).
GRAVEL = re.compile(r"\b(?:gravel|pebbles?|river ?rock|cobbles?|crushed (?:rock|stone)|decomposed granite|dg|sand|road ?base|aggregate)\b", re.IGNORECASE)
STRIP = re.compile(r"\b(?:parkway|curb|street|sidewalk|hell ?strip|strip)\b", re.IGNORECASE)
SPARE = 1.10                     # 10% more than the sum: some is lost, and the ground is never flat
FOR = (("fountain", r"fountain|water feature|basin"), ("fire_pit", r"fire ?pit"), ("patio_seating", r"patio|seating|terrace"),
       ("path_walkway", r"path|walk|walkway|stepping"), ("vegetable_beds", r"raised bed|vegetable"))
ACROSS = re.compile(r"(\d+(?:\.\d+)?)\s*-?\s*(?:ft|foot|feet)\.?(?:[- ]wide)?[- ](?:diameter|circle|round|across)", re.IGNORECASE)
SQFT = re.compile(r"(\d[\d,]*)\s*(?:sq\.? ?ft|square feet)", re.IGNORECASE)


def cubic_yards(sqft, inches):
    """What to order: up to the next tenth under 1 cubic yard, else the next half."""
    need, step = sqft * inches / 324, 0.1 if sqft * inches < 324 else 0.5
    return round(math.ceil(need / step - 1e-9) * step, 1)


def _ground(item, features, beds, covered):
    """(sq ft, words) of the ground a loose material is for, or None when its name doesn't say and mulch already covers the beds."""
    m = SQFT.search(item)
    if m:
        return int(m[1].replace(",", "")), ""
    m = ACROSS.search(item)
    if m:
        return math.pi * float(m[1]) ** 2 / 4, ""
    for feature, words in FOR:
        if re.search(rf"\b(?:{words})s?\b", item, re.IGNORECASE) and feature in features:
            return FEATURE_SQFT[feature], {"path_walkway": "the walk", "patio_seating": "the patio"}.get(feature, "the " + feature.replace("_", " "))
    return None if covered else (beds, "the beds")


def materials(rows, prefs, features_out, beds):
    """The materials with amounts worked out from an area and a depth. What can't be worked out keeps the plan's guess and says so."""
    out, features = [], [f for f in prefs.get("features") or [] if f not in (features_out or ())]
    loose = [str(m.get("item")) for m in rows if GRAVEL.search(str(m.get("item"))) and not MULCH.search(str(m.get("item")))]
    # Mulch, or a second gravel, and nobody can say which of them covers the beds.
    covered = any(MULCH.search(str(m.get("item"))) for m in rows) or sum(_ground(i, features, beds, True) is None for i in loose) > 1
    mulches, main = [str(m.get("item")) for m in rows if MULCH.search(str(m.get("item"))) and "yard" in str(m.get("unit")).lower()], None
    if len(mulches) > 1:         # two mulches never both cover all the beds: the first without a place of its own does
        main = next((i for i in mulches if not STRIP.search(i) and _ground(i, features, beds, True) is None), mulches[0])
    for m in rows:
        item, unit = str(m.get("item")), str(m.get("unit")).lower()
        deep = DEPTH.search(item)
        if MULCH.search(item) and "yard" in unit:
            inches = min(6.0, max(1.0, float(deep[1]))) if deep else 3.0
            if main and item != main:
                ground = None if STRIP.search(item) else _ground(item, features, beds, True)
                sqft = max(1, int(round(ground[0]))) if ground else 100
                out.append({**m, "quantity": cubic_yards(sqft, inches), "note": f"for about {sqft:,} sq ft{' of ' + ground[1] if ground and ground[1] else ''}, {inches:g} in deep"
                            + ("" if ground else ": measure your own and order to match")})
                continue
            out.append({**m, "quantity": math.ceil(beds * inches / 324 * 2) / 2, "note": f"for about {beds:,} sq ft, {inches:g} in deep"})
            continue
        ground = _ground(item, features, beds, covered) if GRAVEL.search(item) and ("yard" in unit or "ton" in unit) else None
        if ground:
            inches = min(8.0, max(1.0, float(deep[1]))) if deep else 3.0 if re.search(r"granite|\bdg\b|base", item, re.IGNORECASE) else 2.0
            sqft = max(1, int(round(ground[0])))
            out.append({**m, "quantity": cubic_yards(sqft * SPARE, inches), "unit": "cubic yards",
                        "note": f"for about {sqft:,} sq ft{' of ' + ground[1] if ground[1] and ground[1] != 'the beds' else ''}, {inches:g} in deep, with 10% spare"})
        elif re.search(r"\bkit|controller|timer|\beach\b|piece|roll", item + " " + unit, re.IGNORECASE):
            out.append(m)
        else:
            out.append({**m, "note": "a first guess: measure before you buy"})
    return out


EXTRA = re.compile(r"\b(?:extra|additional|spares?|more than)\b", re.IGNORECASE)
COUNTED = re.compile(rf"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|dozen)\b", re.IGNORECASE)


def tips(texts, rows):
    """The buying tips, with a tip about extra plants worked out from the list itself: "about 3 extra" was a tenth of another number."""
    out, small = [], [r for r in rows if r.get("spacing_ft") and r["spacing_ft"] <= 4 and r["quantity"] >= 5]
    most = max(small, key=lambda r: r["quantity"], default=None)
    for text in texts:
        if not (EXTRA.search(str(text)) and COUNTED.search(str(text))):
            out.append(text)
        elif most:
            n = math.ceil(most["quantity"] / 10)
            out.append(f"Buy about 10% extra of the smaller plants, for the ones that don't make it: {n} more {most['name']}, for example.")
            most = None
    return out


# ---------- the plan's own words ----------

_ONE = r"(?:\d{1,3}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a dozen)"
_MANY = rf"(?<![\w$.\-–])(?!1\s){_ONE}(?:\s*(?:-|–|to|or)\s*{_ONE})?\s*(?:x\s+|×\s*)?\s+"
_POT = r"(?:\d+|one|two|three|five|fifteen)[- ]gal(?:lon)?|(?:4|four)[- ]inch"
_SIZE = rf"(?:(?:new|small|young|clipped|dwarf|low|matching|evenly spaced|{_POT})\s+){{0,2}}"
# The size of the pot is on the shopping list too.
_POTS = re.compile(rf",?\s*\((?:{_POT})(?:\s+(?:pots?|containers?|cans?|size))?\)|,?\s+(?:in|from)\s+(?:{_POT})\s+(?:pots?|containers?|cans?)\b", re.IGNORECASE)


_FEET = r"\d+(?:\.\d+)?(?:\s*(?:-|–|to)\s*\d+(?:\.\d+)?)?\s*(?:in\.?|inch(?:es)?|ft\.?|feet|foot)"
_APART = rf"(?:{_FEET}\s*(?:o\.\s?c\.|on[- ]center|spacing|apart(?:\s+on center)?)|spaced\s+(?:about\s+)?{_FEET}(?:\s+(?:apart|on center|o\.c\.))?)"
_BRACKETED = re.compile(rf"\s*\((?:planted\s+)?(?:at\s+)?{_APART}\)", re.IGNORECASE)
_LOOSE = re.compile(rf",?\s+(?:planted\s+)?(?:at\s+)?{_APART}(?![\w(])", re.IGNORECASE)
_FIRST = re.compile(rf"(?<=\()(?:at\s+)?{_APART},\s*", re.IGNORECASE)


def without_counts(text, patterns):
    """The text without "7" in "7 Cleveland sage" and "Cleveland sage (7, 2 ft)", and without distances between plants. The shopping
    list has both. patterns: the plants' names as regular expressions."""
    text = str(text or "")
    for pattern in (_POTS, _BRACKETED, _FIRST, _LOOSE):
        text = pattern.sub("", text)
    for name in patterns:
        def gone(m):
            before = m.string[:m.start()]           # "18 in. tall" doesn't end a sentence
            return m[1].upper() if not before.strip() or re.search(r"[a-z)]{3,}[.!?]\s+$", before) else m[1]
        text = re.sub(rf"(?i){_MANY}(?={_SIZE}{name}\b)(['’‘]?\w)", gone, text)
        text = re.sub(rf"(?i)(\b{name}['’]?)\s*\({_ONE}\)", r"\1", text)
        text = re.sub(rf"(?i)(\b{name}['’]?\s*\(){_ONE},\s*", r"\1", text)
    return text


def is_tree(name):
    found = plant_list.find(name)
    return bool(found and found["type"] == "tree")
