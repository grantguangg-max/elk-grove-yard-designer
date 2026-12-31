"""Project Pass extras (ADR-0016): DIY shopping list, printable plan, rebate pack.

The shopping list (container sizes, materials, and which plants there are more
of) is written by Claude Haiku the first time a Pass holder opens a design's plan,
from the design's own plan text, then saved on the design so it's made only once.
How many of each plant comes from the size of the beds, in code (quantities.py).
The rebate figures are arithmetic from the design's size and lawn choice.
"""
import json
import math
import re
from decimal import Decimal
import os

import ai
import estimate
import map_spots
import quantities
import plant_facts
import plants as plant_list
from common import client, log, now, table

CONTAINERS = {"4-inch", "1 gallon", "5 gallon", "15 gallon", "24-inch box", "flat", "seed"}
LIST_VERSION = 2  # 2: adds botanical names for the City's plant coverage worksheet
COVERAGE_TARGET = 60  # City of Sacramento: 60% plant coverage at maturity, 5+ plants, very low/low water
REBATE_RATE = 2.50
REBATE_CAP = 5000

SYSTEM = ("You are an experienced landscape designer in the Sacramento Valley. You turn a design plan into a "
          "homeowner's shopping list. Use only the plants named in the plan. Answer with JSON only.")


def _question(design):
    a = design.get("analysis") or {}
    prefs = design.get("prefs") or {}
    plan = {
        "yard_sqft": prefs.get("sqft"), "style": (prefs.get("labels") or {}).get("style"),
        "summary": a.get("design_summary"), "zones": a.get("zones"), "plants": [p.get("name") for p in a.get("plants") or []],
        "materials": a.get("materials"),
    }
    return ("Design plan:\n" + json.dumps(plan, default=str) + "\n\n"
            "Return one JSON object with exactly these keys:\n"
            '"plants": one object per plant in the plan {"name": exactly as in the plan, "botanical_name": its '
            'botanical name including the cultivar if named (e.g. "Arctostaphylos \'Howard McMinn\'"), "quantity": a whole number '
            'as in the zones, so it shows which plants there are more of, "container": one of "4-inch", "1 gallon", "5 gallon", '
            '"15 gallon", "24-inch box", "flat", "seed", "mature_width_ft": the full-grown width in feet that growers publish, unclipped, never the closer spacing of a hedge, '
            '"where": the zone it goes in, a few words}.\n'
            '"materials": up to 6 objects {"item": e.g. "Shredded bark mulch, 3 inches deep", "quantity": a number, '
            '"unit": e.g. "cubic yards", "tons", "linear feet", "kit"}. Say in "item" how deep a loose material goes and what it is for, e.g. "Pea gravel, 1 inch deep, around the fountain".\n'
            '"tips": up to 3 short buying or planting tips for this list (e.g. plant in fall), with no numbers of plants.')


def _clean(raw, allowed_names):
    plants = []
    names = {n.lower(): n for n in allowed_names}
    for p in (raw.get("plants") or [])[:10]:
        if not isinstance(p, dict):
            continue
        name = names.get(str(p.get("name", "")).strip().lower())
        if not name:
            continue
        try:
            qty = max(1, min(500, int(round(float(p.get("quantity", 1))))))
            width = max(0.5, min(40.0, float(p.get("mature_width_ft", 2))))
        except (TypeError, ValueError):
            continue
        container = str(p.get("container", "1 gallon"))
        plants.append({"name": name, "botanical_name": str(p.get("botanical_name", ""))[:80], "quantity": qty,
                       "container": container if container in CONTAINERS else "1 gallon",
                       "mature_width_ft": round(width, 1), "where": str(p.get("where", ""))[:80]})
    materials = []
    for m in (raw.get("materials") or [])[:6]:
        if not isinstance(m, dict) or not m.get("item"):
            continue
        try:
            qty = float(m.get("quantity", 0))
        except (TypeError, ValueError):
            continue
        if 0 < qty < 100000:
            materials.append({"item": str(m["item"])[:80], "quantity": round(qty, 1), "unit": str(m.get("unit", ""))[:20]})
    tips = [str(t)[:200] for t in (raw.get("tips") or [])[:3] if str(t).strip()]
    return {"plants": plants, "materials": materials, "tips": tips}


# v24.3: what a design keeps isn't bought, and only the estimate gives prices.
# v27.1: only words that belong to the plant itself count. "Keep existing shrubs visible: 6 Pacific Mist manzanita"
# marked 15 new manzanitas as kept, so they were left off the list a Pass buyer shops from.
_STAYS = r"(?:existing|retained|kept|stays?|remains?|already there|to (?:remain|stay|keep))\b(?!\s+(?:low|short|small|under|below|clear|trimmed|at|to|about|\d))"
_KEEP = r"\b(?:keep(?:ing)?|kept|retain(?:ed|ing)?|existing)\s+(?:(?:the|all|both|your|\d+|two|three|four)\s+){0,2}"
# What can stand between "keep" and the plant's name: "the mature", "roses and". Not another place, action or number.
_BETWEEN = r"(?:(?!(?:add|plant|with|for|under|in|behind|front|of|along|new|then|visible|clear|by|around|near|beside|below|above|to|from|so)\b)[a-z'-]+\s+){0,4}"
_COUNT = r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|a dozen)\s*(?:x\s+)?"
_NUM = r"\$\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s?[kK]\b)?"
_AMOUNT = re.compile(r"(?:\s*\(|\s+)(?:for |at |costing |costs? |of )?(?:about |around |roughly |approximately |approx\. |~)?"
                     + _NUM + r"(?:\s*(?:-|–|to)\s*" + _NUM.replace(r"\$\s?", r"\$?\s?") + r")?\)?")


def _word(name):
    """A pattern for a plant's name, one or many: "California poppy" and "California poppies"."""
    core = re.sub(r"\s*\(.*?\)", "", str(name)).strip()
    if not core:
        return ""
    return rf"{re.escape(core[:-1])}(?:y|ies)" if core[-1] in "yY" else rf"{re.escape(core)}(?:e?s)?"


def existing_names(plants, zones):
    """Names of plants the design keeps rather than plants (a zone says "Orange tree (existing young tree
    retained)"). They belong in the picture, not on the shopping list."""
    text = " ".join(str(z.get("design", "")) + " " + str(z.get("where", "")) for z in zones or [] if isinstance(z, dict))
    found = set()
    for p in plants or []:
        name = str(p.get("name", "")) if isinstance(p, dict) else str(p)
        core = _word(name)
        if not core:
            continue
        name_ = rf"{core}\b"
        after = rf"{name_}(?:\s*\((?:[a-z-]+,?\s+){{0,2}}{_STAYS}|,?\s*(?:is|are|that|which|—|-)?\s*{_STAYS})"
        before = rf"{_KEEP}{_BETWEEN}{name_}"
        # A number right before the name means plants to buy, unless "keep" comes right before the number.
        bought = re.search(rf"(?i)(?<!keep )(?<!retain )(?<!existing )(?<!the )(?<![\d-]){_COUNT}{name_}(?!\s*\((?:[a-z-]+,?\s+){{0,2}}{_STAYS})", text)
        if re.search(rf"(?i)\b{after}|{before}", text) and not bought:
            found.add(name)
    return found


# Words that many plants share, so they don't tell which plant a bed is about.
_COMMON = {"grass", "blue", "white", "green", "gray", "silver", "purple", "yellow", "orange", "pink", "gold", "golden", "dwarf", "compact",
           "similar", "california", "western", "common", "small", "large", "native", "plant", "shrub", "bush", "tree", "cultivar", "clipped"}


def unplaced(plants, zones):
    """Names of listed plants that no planting area mentions (v27.1): nobody could say where they go or how many to buy."""
    text = " ".join(str(z.get("design", "")) + " " + str(z.get("where", "")) for z in zones or [] if isinstance(z, dict)).lower()
    out = []
    for p in plants or []:
        name = str(p.get("name", "") if isinstance(p, dict) else p).lower()
        words = [w for w in re.findall(r"[a-z]{4,}", name) if w not in _COMMON]
        whole = re.sub(r"\s*\(.*?\)", "", name).strip()
        if whole and whole not in text and not any(re.search(rf"\b{_word(w)}\b", text) for w in words):
            out.append(p.get("name") if isinstance(p, dict) else p)
    return out


def without_names(text, names):
    """That text without these plants: "(toyon, coyote brush)" becomes "(coyote brush)". A sentence about nothing else goes."""
    text = str(text or "")
    for name in names:
        n = _word(name)
        text = re.sub(rf"(?i)\b{n}\s*,\s*(?:(?:and|or)\s+(?=[^,.;()]*,))?", "", text)
        text = re.sub(rf"(?i),?\s+(?:and|or)\s+{n}\b(?=\s*(?:[,.;:)]|$))", "", text)
        text = re.sub(rf"(?i)\b{n}\s+(?:and|or)\s+", "", text)
        text = " ".join(x for x in re.split(r"(?<=[.;])\s+", text) if not re.search(rf"(?i)\b{n}\b", x))
    return text.strip()


# v27.1: where the path runs. The plan is written first, and the picture may take another way to the same door.
_ROUTE = re.compile(r"\b(?:from|between)\s+(?:the\s+)?([^,.;]{3,60}?)\s+(?:to|and)\s+(?:the\s+)?([^,.;()]{3,60}?)"
                    r"(?=\s*(?:[,.;()]|$)|\s+(?:in|with|at|that|which|while|flanked|lined|and|through|along|for|on|via|past|around)\b)", re.IGNORECASE)
_PLACES = [("sidewalk", r"sidewalk|street|curb"), ("driveway", r"driveway"), ("gate", r"gate"), ("patio", r"patio|terrace"),
           ("house", r"door|porch|steps?|entry|entrance|front walk|walkway|landing|house")]


def _place(text):
    return next((name for name, words in _PLACES if re.search(rf"\b(?:{words})\b", str(text), re.IGNORECASE)), "")


def _route(text):
    m = _ROUTE.search(str(text or ""))
    ends = (_place(m[1]), _place(m[2])) if m else ("", "")
    return (m, set(ends)) if all(ends) and ends[0] != ends[1] else (None, set())


def as_drawn(zones, summary, seen):
    """The plan's path without the start it names, when the review saw the drawn one start somewhere else (v27.1):
    (zones, summary). The review's own start isn't written instead: asked twice about one picture, it once named two."""
    ends = _route(seen)[1] if ";" not in str(seen or "") else set()
    if "house" not in ends:
        return zones, summary

    def fixed(text):
        parts = re.split(r"(?<=[.;])(\s+)", str(text or ""))
        for i, part in enumerate(parts):
            m, planned = _route(part)
            if m and "house" in planned and planned != ends and re.search(r"\b(?:path|pathway|walkway)\b", part, re.IGNORECASE):
                end = m[2] if _place(m[2]) == "house" else m[1]
                parts[i] = part[:m.start()] + f"to the {end.strip()}" + part[m.end():]
        return "".join(parts)
    out = []
    for z in zones:
        new = {**z, "where": fixed(z.get("where")), "design": fixed(z.get("design"))}
        if new != z:
            new["design"] = new["design"].rstrip() + " The picture shows where it starts."
        out.append(new)
    return out, fixed(summary)


def shorten(text, limit):
    """At most that long, cut between words."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:(") + "…"


def strip_amounts(text):
    """Phasing in words only: the costs come from the estimate, so a model's own figures can't disagree."""
    out = _AMOUNT.sub("", str(text or ""))
    out = re.sub(r",\s*([:;.])", r"\1", re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s{2,}", " ", out)))
    return re.sub(r",(?:\s*,)+", ",", out).strip()          # "Phase 2, about $4,000, when" left two commas


def _rated(plants):
    """A plant whose water use nobody had checked gets our list's rating, once the plant is on it (ADR-0064): the page said "very low" and
    the City's worksheet "not confirmed" for the same dwarf olive."""
    words = {"VL": "very low", "LO": "low", "M": "moderate", "H": "high"}
    out = []
    for p in plants:
        rated = words.get(plant_list.rating(p.get("name"))) if p.get("water_checked") is False else None
        out.append({**p, "water": rated, "water_checked": True, "water_source": "WUCOLS"} if rated else p)
    return out


def _short_names(plants):
    """Patterns for a plant called by part of its name: "six Lomandra" for "Lomandra 'Katrinus Deluxe'" (ADR-0064). Only words of its own."""
    out = []
    for p in plants:
        name = str(p.get("name") or "")
        if p.get("existing") or quantities.is_tree(name):
            continue
        own = [w for w in re.findall(r"[A-Za-z]{4,}", name) if w.lower() not in _COMMON]
        if own:
            every = "|".join(re.escape(w) for w in re.findall(r"[A-Za-z]+", name))
            out.append(rf"['’‘]?(?:(?:{every})['’]?\s+['’‘]?){{0,3}}(?:{'|'.join(_word(w) for w in own)})")
    return out


def public_analysis(design):
    """The plan as shown, with v24.3's rules applied to designs made before them: plants the
    design keeps are marked, and phasing has no prices of its own."""
    a = dict(design.get("analysis") or {})
    if not a:
        return a
    kept = existing_names(a.get("plants"), a.get("zones"))
    # The mark saved with the design is worked out again: before v27.1 it could be wrong.
    a["plants"] = [{**{k: v for k, v in p.items() if k != "existing"},
                    **({"existing": True} if p.get("name") in kept and not p.get("chosen") else {})}
                   for p in a.get("plants") or []]
    a["plants"] = _rated(a["plants"])
    # ADR-0057: how many comes from the size of the beds, on the shopping list. The planner's own counts say something else.
    words = [_word(p.get("name")) for p in a["plants"] if not p.get("existing") and p.get("name") and not quantities.is_tree(p["name"])]
    words = [w for w in words if w] + _short_names(a["plants"])
    if a.get("zones"):
        a["zones"] = [{**z, "design": quantities.without_counts(z.get("design"), words)} for z in a["zones"]]
    if a.get("design_summary"):
        a["design_summary"] = quantities.without_counts(a["design_summary"], words)
    if a.get("phasing"):
        a["phasing"] = strip_amounts(a["phasing"])
    # v29.1: what our plant list knows wins over what the planner wrote, in designs made before too.
    a["plants"], _ = plant_facts.corrected(a["plants"])
    a["zones"] = [{**z, "design": plant_facts.without_wrong_colours(z.get("design"), a["plants"])} if isinstance(z, dict) else z
                  for z in a.get("zones") or []]
    if a.get("design_summary"):
        a["design_summary"] = plant_facts.without_wrong_colours(a["design_summary"], a["plants"])
    return a


def has_list(design):
    """True if the design's shopping list is made (and current), or it has no plants to list."""
    return _current(design) or not _names(design)


def _current(design):
    """True if the saved list is new enough and was made for every plant to buy (v27.1): a list made while a new
    plant was marked as kept misses it, so it is made once more."""
    saved = design.get("shopping")
    if not saved or int(saved.get("version", 1)) < LIST_VERSION:
        return False
    marked = {p.get("name") for p in (design.get("analysis") or {}).get("plants") or [] if p.get("existing")}
    known = {p.get("name") for p in saved.get("plants") or []} | set(saved.get("asked") or [])
    return not (marked & set(_names(design))) - known


def _names(design):
    """The plants to buy: everything the plan lists except plants the design keeps (v24.3)."""
    a = design.get("analysis") or {}
    plants = [p for p in a.get("plants") or [] if p.get("name")]
    kept = existing_names(plants, a.get("zones"))
    return [p["name"] for p in plants if p.get("chosen") or (p["name"] not in kept and not p.get("optional"))]


def make_list(design):
    """Ask the model for the list (no saving: the whole-home plan calls this from threads)."""
    raw = ai.ask_json([], SYSTEM, _question(design), max_tokens=2500, temperature=0.2, label="shopping")
    result = _clean(raw, _names(design))
    result["generated_at"] = now()
    result["version"] = LIST_VERSION
    result["asked"] = _names(design)
    shown = preview(design)
    if shown:
        result["preview"] = shown
    return result


def save_list(design, result):
    table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET shopping = :s",
                        ExpressionAttributeValues={":s": json.loads(json.dumps(result), parse_float=Decimal)})
    log("shopping_list_made", design=design["pk"][7:], plants=len(result["plants"]))
    return result


def shopping(design, beds=None, fit=None):
    """The design's shopping list, made on first use and saved. Lists saved before v24.3
    may name a plant the design keeps: it's left off here, not bought. fit: see fitted()."""
    if _current(design):
        buy = set(_names(design))
        saved = design["shopping"]
        return _sized(design, {**saved, "plants": [p for p in saved.get("plants") or [] if p.get("name") in buy]}, beds, fit)
    if not _names(design):
        return {"plants": [], "materials": [], "tips": []}
    return _sized(design, save_list(design, make_list(design)), beds, fit)


def preview(design):
    """One plant of the shopping list for the free page (ADR-0059): from the list when there is one, else worked out. None when no plant fits."""
    if _current(design):
        saved = design["shopping"]
        shop = saved_shopping(design)
        rows = shop["plants"]
        shown = (saved.get("preview") or {}).get("name")
        row = next((r for r in rows if r.get("name") == shown), None) or next((r for r in rows if r.get("spacing_ft")), None)
        return {**{k: row[k] for k in ("name", "quantity", "container", "spacing_ft")},
                "bed_sqft": shop.get("bed_sqft") or 0} if row and row.get("spacing_ft") else None
    buy = set(_names(design))
    plants = [p for p in (design.get("analysis") or {}).get("plants") or [] if p.get("name") in buy]
    return quantities.preview(plants, design.get("prefs") or {}, _features_out(design))


def _features_out(design):
    return (design.get("estimate") or {}).get("features_out") or ()


def _sized(design, shop, beds=None, fit=None):
    """The quantities for this yard. Only the model's own answer is saved; this is worked out each time (ADR-0057)."""
    return quantities.sized(shop, design.get("prefs") or {}, _features_out(design), beds, fit)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def rebate(design, shop):
    """Rough City of Sacramento rebate figures and the City's project checks (the City decides)."""
    prefs = design.get("prefs") or {}
    grass = estimate.grass_sqft(prefs) if prefs.get("sqft") else 0
    listed = {p.get("name"): p for p in _rated((design.get("analysis") or {}).get("plants") or [])}
    rows, coverage, count, thirsty, unchecked = [], 0.0, 0, [], []
    for p in shop.get("plants") or []:
        qty = int(_num(p.get("quantity")))
        each = int(math.pi * (_num(p.get("mature_width_ft")) / 2) ** 2 + 0.5)     # whole square feet, like the City's own chart (ADR-0073)
        total = int(round(qty * each))
        w = listed.get(p.get("name"), {}).get("water", "")
        # Designs since v21.1 say whether the water use was checked (WUCOLS); a rating only the
        # AI gave isn't counted. Older designs don't say, and keep counting as before.
        maybe = listed.get(p.get("name"), {}).get("water_checked") is False and w in ("very low", "low", "")
        seed = p.get("container") == "seed"          # a packet, not a plant: nobody knows how many come up, so it isn't counted (ADR-0073)
        dry = w not in ("moderate", "high", "not rated") and not maybe  # "" = an older design without a rating
        eligible = dry and not seed
        if eligible:
            coverage += total
            count += qty
        elif maybe:
            unchecked.append(p.get("name"))
        elif not dry:
            thirsty.append(p.get("name"))
        rows.append({"name": p.get("name"), "botanical_name": p.get("botanical_name", ""), "water": w,
                     "each_sqft": each, "quantity": qty, "total_sqft": total,
                     "eligible": eligible, **({"unchecked": True} if maybe else {}), **({"thirsty": True} if not dry and not maybe else {}), **({"seed": True} if seed else {})})
    pct = int(round(100 * coverage / grass)) if grass else None
    # Only plants where the grass is now count, and we don't know which those are. Spread evenly over all the beds, this is what would.
    beds = int(_num(shop.get("bed_sqft")))
    even = int(round(100 * coverage / max(grass, beds))) if grass else None
    checks = []
    if grass:
        checks = [
            {"label": f"At least {COVERAGE_TARGET}% plant coverage at maturity", "ok": even >= COVERAGE_TARGET,
             "detail": f"About {pct}% of the {grass:,} sq ft converted, counting only very low and low water plants and only if they all stand where the grass is now."
                       + (f" Spread evenly over all {beds:,} sq ft of beds, it would be about {even}%." if even < pct else "")
                       + ("" if even >= COVERAGE_TARGET else " Add plants or choose wider-growing ones before you apply.")},
            {"label": "At least 5 plants", "ok": count >= 5, "detail": f"{count} eligible plants on the list."},
            {"label": "Only very low or low water plants", "ok": not thirsty and not unchecked,
             "detail": water_detail(thirsty, unchecked)},
            {"label": "No artificial turf", "ok": "synthetic_turf" not in (prefs.get("features") or []),
             "detail": "Artificial turf doesn't qualify." if "synthetic_turf" in (prefs.get("features") or [])
                       else "This design has none."},
        ]
    return {
        "grass_sqft": grass,
        "estimate": int(min(REBATE_CAP, grass * REBATE_RATE)),
        "coverage_sqft": int(round(coverage)),
        "coverage_pct": pct,
        "coverage_target": COVERAGE_TARGET,
        "checks": checks,
        "worksheet": rows,
        "lawn_choice": ((prefs.get("labels") or {}).get("lawn") or prefs.get("lawn") or ""),
    }


def saved_shopping(design):
    """The saved shopping list (kept plants left off), or None. Never asks the model."""
    if _current(design):
        return shopping(design, *tape(design))
    return None


def rebate_status(design):
    """v24.3: one honest line about the City rebate for the result page. "met" only when the full
    checks ran (a shopping list exists); "changes" when a check fails, even without a list (thirsty
    plants, turf); otherwise "unchecked". None when the design replaces no grass."""
    prefs = costed(design)[0]
    grass = estimate.grass_sqft(prefs) if prefs.get("sqft") else 0
    if not grass:
        return None
    a = public_analysis(design)
    shop = saved_shopping(design)
    if shop is not None:
        checks = rebate({**design, "analysis": a, "prefs": prefs}, shop)["checks"]
        failing = [c["label"] for c in checks if not c["ok"]]
    else:
        buy = [p for p in a.get("plants") or [] if not p.get("existing") and not p.get("optional")]
        thirsty = [p for p in buy if p.get("water") in ("moderate", "high", "not rated")
                   or (p.get("water_checked") is False and p.get("water") in ("very low", "low"))]
        failing = (["Only very low or low water plants"] if thirsty else []) + \
                  (["No artificial turf"] if "synthetic_turf" in (prefs.get("features") or []) else [])
    status = "changes" if failing else ("met" if shop is not None else "unchecked")
    return {"status": status, "changes": failing, "estimate": int(min(REBATE_CAP, grass * REBATE_RATE)),
            "grass_sqft": grass}


def water_detail(thirsty, unchecked):
    if not thirsty and not unchecked:
        return "All plants on the list are very low or low water."
    parts = []
    if thirsty:
        parts.append("Swap these plants, which aren't very low or low water: " + ", ".join(thirsty) + ".")
    if unchecked:
        parts.append("We couldn't confirm the water use of " + ", ".join(unchecked) + ", so they aren't counted. "
                     "Look them up in WUCOLS (Region 2) before you apply, or swap them.")
    return " ".join(parts)


def _presign(key, filename=None):
    params = {"Bucket": os.environ["MEDIA_BUCKET"], "Key": key}
    if filename:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    return client("s3").generate_presigned_url("get_object", Params=params, ExpiresIn=3600)


def measured_beds(text):
    """Square feet of beds the homeowner measured for the planting map (ADR-0062), or None when it isn't a sensible number."""
    text = str(text or "")
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 5 and 20 <= int(text) <= 20000 else None


def _feet(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError("measurement")
    return round(float(value), 2)


def clean_yard(form):
    """The homeowner's tape measurements for the planting map (ADR-0072), only the fields web/plantmap.js knows. ValueError when they aren't sensible."""
    def part(name):
        value = form.get(name) or {}
        if not isinstance(value, dict):
            raise ValueError(name)
        return value
    drive, walk, spots = part("drive"), part("walk"), form.get("spots") or []
    if drive.get("side") not in ("left", "right", "none") or not isinstance(spots, list) or len(spots) > 8:
        raise ValueError("yard")
    return {
        "width": _feet(form.get("width"), 10, 200), "depth": _feet(form.get("depth"), 5, 200),
        "drive": {"side": drive["side"], "width": _feet(drive.get("width", 0), 0, 200)},
        "walk": {"on": walk.get("on") is True, "left": _feet(walk.get("left", 0), 0, 200), "width": _feet(walk.get("width", 0), 0, 20)},
        "lawn": {"width": _feet(part("lawn").get("width", 0), 0, 200)}, "strip": {"depth": _feet(part("strip").get("depth", 0), 0, 60)},
        "spots": [{"x": _feet(s.get("x"), 0, 200), "y": _feet(s.get("y"), 0, 270), "w": _feet(s.get("w"), 0.5, 60),
                   "kind": s["kind"] if s.get("kind") in ("shrub", "tree", "flat") else "shrub"} for s in spots if isinstance(s, dict)],
        "at": int(_feet(form.get("at", 0), 0, 10 ** 14)),
    }


def fitted(text):
    """{place on the list: how many have room} from "4-6.2-0": what the planting map could place in the measured beds (ADR-0062). Anything else is {}."""
    text = str(text or "")
    if len(text) > 200 or not re.fullmatch(r"[0-9]{1,2}-[0-9]{1,3}(\.[0-9]{1,2}-[0-9]{1,3})*", text):
        return {}
    return {int(i): int(n) for i, n in (part.split("-") for part in text.split("."))}


def is_front(prefs):
    """A front yard, also one the homeowner gave a name of its own ("Main yard") when the photo shows a front yard."""
    return prefs.get("area") == "front" or (prefs.get("area") == "other" and prefs.get("photo_area") == "front")


def yard_beds(yard):
    """Square feet of beds in saved tape measurements: the same sum as yard() in web/plantmap.js, which a test compares. None without sensible ones."""
    try:
        width, depth, drive, walk = float(yard["width"]), float(yard["depth"]), yard["drive"], yard["walk"]
        paved = float(drive["width"]) if drive["side"] != "none" else 0.0
        left, right = (paved, width) if drive["side"] == "left" else (0.0, width - paved)
        lawn = min(float(yard["lawn"]["width"]), right - left)
        if lawn > 0:                             # lawn that stays lies at the side away from the driveway
            left, right = (left + lawn, right) if paved and drive["side"] == "right" else (left, right - lawn)
        widths, at = [], left
        if walk["on"]:
            start = float(walk["left"])
            if start > at:
                widths.append(min(start, right) - at)
            at = max(at, start + float(walk["width"]))
        if right > at:
            widths.append(right - at)
        ground = sum(w * depth for w in widths if w >= 1) + float(yard["strip"]["depth"]) * (width - paved)
        stays = sum(math.pi * float(s["w"]) ** 2 / 4 for s in yard.get("spots") or [])
        return measured_beds(int(math.floor(max(ground * 0.3, ground - stays) + 0.5)))
    except (KeyError, TypeError, ValueError):
        return None


def tape(design):
    """(beds, fit) from the measurements saved with a design (ADR-0072), or (None, None)."""
    yard = design.get("yard")
    beds = yard_beds(yard) if yard and is_front(design.get("prefs") or {}) else None
    return (beds, fitted(yard.get("fit"))) if beds else (None, None)


def costed(design, beds=None):
    """(choices, estimate) with the size, the lawn and the price the tape gives, or the photo's own when nothing was measured. Every page that shows a
    design's cost or rebate asks here, so they all have one number (ADR-0066, ADR-0076). beds: from the plan page, before they are saved."""
    prefs, cost = design.get("prefs") or {}, design.get("estimate") or {}
    beds = beds or tape(design)[0]
    if not (beds and cost and prefs.get("sqft") and prefs.get("style") in estimate.STYLE_RATES):
        return prefs, cost
    ground = quantities.planted_beds(beds, prefs, _features_out(design))
    return estimate.measured_prefs(prefs, ground), estimate.measured(prefs, ground, cost)


def full_plan(design, beds=None, fit=None):
    shop = shopping(design, beds, fit if beds else None)
    prefs = design.get("prefs") or {}
    priced = bool(prefs.get("sqft")) and prefs.get("style") in estimate.STYLE_RATES
    sized, cost = costed(design, beds) if beds else (prefs, design.get("estimate") or {})
    before = design.get("before_key") or design.get("clean_key")
    stamp = design["pk"][7:15]
    return {
        "id": design["pk"][7:],
        "created_at": design.get("created_at"),
        "expires_at": design.get("expires_at"),
        "prefs": prefs,
        "analysis": public_analysis(design),
        "estimate": cost,
        "estimate_parts": estimate.parts(sized, cost or None) if priced else [],
        "image_size": design.get("image_size"),
        "before_url": _presign(before),
        "after_url": _presign(design["design_key"]),
        "download_before": _presign(before, f"yardviz-{stamp}-before.jpg"),
        "download_after": _presign(design["design_key"], f"yardviz-{stamp}-design.jpg"),
        "shopping": {**shop, "plants": [{**p, "look": plant_facts.drawing(p.get("name"))} for p in shop.get("plants") or []]},
        "rebate": rebate({**design, "prefs": sized}, shop),
        "seen": map_spots.saved(design),
        "yard": design.get("yard"),
    }
