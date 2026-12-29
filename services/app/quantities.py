"""How many plants to buy, worked out from the size of the beds (ADR-0057).

The text model used to pick the numbers. It likes groups of 5 to 9, whatever the yard: in nine saved designs the plants would cover
12% to 106% of the yard when full grown. Now the model only says which plants there are more of, and code sets the numbers so that
together, at full width, they fill the beds. The shopping list, the City's coverage worksheet and the mulch all use the same beds.
Every number that is our own choice is in this file.
"""
import math
import re

import estimate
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
    """This plant on our own list, only when its name or botanical name is exactly that one. "Manzanita" could be several."""
    keys = {plant_list._key(plant.get("name")), plant_list._key(plant.get("botanical_name"))} - {""}
    return next((p for p in plant_list.catalog() if keys & {plant_list._key(p["name"]), plant_list._key(p["botanical"])}), None)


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


def sized(shop, prefs, features_out=(), beds=None):
    """The saved list with the quantities that fill this yard's beds. Worked out each time it is shown, so it always follows the
    design's own size, and lists saved before this get it too without asking the model again. beds: measured with a tape (ADR-0062)."""
    usual = bed_sqft(prefs or {}, features_out)
    beds = beds or usual
    if not beds:
        return shop
    rows, fill, accents = [], [], []
    for p in shop.get("plants") or []:
        ours = listed(p)
        row = {**p, "quantity": max(1, int(_num(p.get("quantity"))))}
        width = (ours or {}).get("width") or _num(p.get("mature_width_ft"))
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
    return {**shop, "plants": rows, "materials": [_mulch(m, beds) for m in shop.get("materials") or []], "bed_sqft": beds}


def _cover(rows):
    """Square feet under these plants when they are full grown."""
    return sum(r["quantity"] * math.pi * (r["mature_width_ft"] / 2) ** 2 for r in rows)


def _mulch(material, beds):
    """Mulch for the same beds: 1 cubic yard covers 324 sq ft one inch deep."""
    if not MULCH.search(str(material.get("item"))) or "yard" not in str(material.get("unit")).lower():
        return material
    deep = DEPTH.search(str(material["item"]))
    inches = min(6.0, max(1.0, float(deep[1]))) if deep else 3.0
    return {**material, "quantity": math.ceil(beds * inches / 324 * 2) / 2}


# ---------- the plan's own words ----------

_ONE = r"(?:\d{1,3}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a dozen)"
_MANY = rf"(?<![\w$.\-–])(?!1\s){_ONE}(?:\s*(?:-|–|to|or)\s*{_ONE})?\s*(?:x\s+|×\s*)?\s+"
_SIZE = r"(?:(?:new|small|young|\d+[- ]gal(?:lon)?|one-gallon|five-gallon|4-inch)\s+){0,2}"


_FEET = r"\d+(?:\.\d+)?(?:\s*(?:-|–|to)\s*\d+(?:\.\d+)?)?\s*(?:in\.?|inch(?:es)?|ft\.?|feet|foot)"
_APART = rf"(?:{_FEET}\s*(?:o\.\s?c\.|on[- ]center|spacing|apart(?:\s+on center)?)|spaced\s+(?:about\s+)?{_FEET}(?:\s+(?:apart|on center|o\.c\.))?)"
_BRACKETED = re.compile(rf"\s*\((?:planted\s+)?(?:at\s+)?{_APART}\)", re.IGNORECASE)
_LOOSE = re.compile(rf",?\s+(?:planted\s+)?(?:at\s+)?{_APART}(?![\w(])", re.IGNORECASE)
_FIRST = re.compile(rf"(?<=\()(?:at\s+)?{_APART},\s*", re.IGNORECASE)


def without_counts(text, patterns):
    """The text without "7" in "7 Cleveland sage" and "Cleveland sage (7, 2 ft)", and without distances between plants. The shopping
    list has both. patterns: the plants' names as regular expressions."""
    text = str(text or "")
    for pattern in (_BRACKETED, _FIRST, _LOOSE):
        text = pattern.sub("", text)
    for name in patterns:
        def gone(m):
            before = m.string[:m.start()]           # "18 in. tall" doesn't end a sentence
            return m[1].upper() if not before.strip() or re.search(r"[a-z)]{3,}[.!?]\s+$", before) else m[1]
        text = re.sub(rf"(?i){_MANY}(?={_SIZE}{name}\b)(\w)", gone, text)
        text = re.sub(rf"(?i)(\b{name}['’]?)\s*\({_ONE}\)", r"\1", text)
        text = re.sub(rf"(?i)(\b{name}['’]?\s*\(){_ONE},\s*", r"\1", text)
    return text


def is_tree(name):
    found = plant_list.find(name)
    return bool(found and found["type"] == "tree")
