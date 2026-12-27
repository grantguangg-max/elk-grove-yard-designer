"""Project Pass extras (ADR-0016): DIY shopping list, printable plan, rebate pack.

The shopping list (quantities, container sizes, mature widths, materials) is
written by Claude Haiku the first time a Pass holder opens a design's plan, from
the design's own plan text, then saved on the design so it's made only once.
The rebate figures are arithmetic from the design's size and lawn choice.
"""
import json
import math
import re
from decimal import Decimal
import os

import ai
import estimate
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
            'consistent with the zones (drifts of 5 to 9 are common), "container": one of "4-inch", "1 gallon", "5 gallon", '
            '"15 gallon", "24-inch box", "flat", "seed", "mature_width_ft": typical mature width in feet, '
            '"where": the zone it goes in, a few words}.\n'
            '"materials": up to 6 objects {"item": e.g. "Shredded bark mulch, 3 inches deep", "quantity": a number, '
            '"unit": e.g. "cubic yards", "tons", "linear feet", "kit"} sized to the yard.\n'
            '"tips": up to 3 short buying or planting tips for this list (e.g. plant in fall, buy 10% extra groundcover).')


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
_KEPT = r"\b(existing|retain|retained|retaining|keep|kept|keeping|already there|stays|remain|remains)\b"
_NUM = r"\$\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s?[kK]\b)?"
_AMOUNT = re.compile(r"(?:\s*\(|\s+)(?:for |at |costing |costs? |of )?(?:about |around |roughly |approximately |approx\. |~)?"
                     + _NUM + r"(?:\s*(?:-|–|to)\s*" + _NUM.replace(r"\$\s?", r"\$?\s?") + r")?\)?")


def existing_names(plants, zones):
    """Names of plants the design keeps rather than plants (a zone says "Orange tree (existing young tree
    retained)"). They belong in the picture, not on the shopping list."""
    text = " ".join(str(z.get("design", "")) + " " + str(z.get("where", "")) for z in zones or [] if isinstance(z, dict))
    found = set()
    for p in plants or []:
        name = str(p.get("name", "")) if isinstance(p, dict) else str(p)
        core = re.escape(re.sub(r"\s*\(.*?\)", "", name).strip())
        if not core:
            continue
        near = rf"(?i)\b{core}\b[^.;]{{0,40}}{_KEPT}|{_KEPT}[^.;]{{0,30}}\b{core}\b"
        if re.search(near, text):
            found.add(name)
    return found


def strip_amounts(text):
    """Phasing in words only: the costs come from the estimate, so a model's own figures can't disagree."""
    out = _AMOUNT.sub("", str(text or ""))
    out = re.sub(r",\s*([:;.])", r"\1", re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s{2,}", " ", out)))
    return out.strip()


def public_analysis(design):
    """The plan as shown, with v24.3's rules applied to designs made before them: plants the
    design keeps are marked, and phasing has no prices of its own."""
    a = dict(design.get("analysis") or {})
    if not a:
        return a
    kept = existing_names(a.get("plants"), a.get("zones"))
    a["plants"] = [{**p, "existing": True} if p.get("name") in kept and not p.get("chosen") else p
                   for p in a.get("plants") or []]
    if a.get("phasing"):
        a["phasing"] = strip_amounts(a["phasing"])
    return a


def has_list(design):
    """True if the design's shopping list is made (and current), or it has no plants to list."""
    if design.get("shopping") and int(design["shopping"].get("version", 1)) >= LIST_VERSION:
        return True
    return not _names(design)


def _names(design):
    """The plants to buy: everything the plan lists except plants the design keeps (v24.3)."""
    a = design.get("analysis") or {}
    plants = [p for p in a.get("plants") or [] if p.get("name")]
    kept = {p["name"] for p in plants if p.get("existing")} | existing_names(plants, a.get("zones"))
    return [p["name"] for p in plants if p["name"] not in kept]


def make_list(design):
    """Ask the model for the list (no saving: the whole-home plan calls this from threads)."""
    raw = ai.ask_json([], SYSTEM, _question(design), max_tokens=2500, temperature=0.2, label="shopping")
    result = _clean(raw, _names(design))
    result["generated_at"] = now()
    result["version"] = LIST_VERSION
    return result


def save_list(design, result):
    table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET shopping = :s",
                        ExpressionAttributeValues={":s": json.loads(json.dumps(result), parse_float=Decimal)})
    log("shopping_list_made", design=design["pk"][7:], plants=len(result["plants"]))
    return result


def shopping(design):
    """The design's shopping list, made on first use and saved. Lists saved before v24.3
    may name a plant the design keeps: it's left off here, not bought."""
    if design.get("shopping") and int(design["shopping"].get("version", 1)) >= LIST_VERSION:
        buy = set(_names(design))
        saved = design["shopping"]
        return {**saved, "plants": [p for p in saved.get("plants") or [] if p.get("name") in buy]}
    if not _names(design):
        return {"plants": [], "materials": [], "tips": []}
    return save_list(design, make_list(design))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def rebate(design, shop):
    """Rough City of Sacramento rebate figures and the City's project checks (the City decides)."""
    prefs = design.get("prefs") or {}
    grass = estimate.grass_sqft(prefs) if prefs.get("sqft") else 0
    listed = {p.get("name"): p for p in (design.get("analysis") or {}).get("plants") or []}
    rows, coverage, count, thirsty, unchecked = [], 0.0, 0, [], []
    for p in shop.get("plants") or []:
        qty = int(_num(p.get("quantity")))
        each = math.pi * (_num(p.get("mature_width_ft")) / 2) ** 2
        w = listed.get(p.get("name"), {}).get("water", "")
        # Designs since v21.1 say whether the water use was checked (WUCOLS); a rating only the
        # AI gave isn't counted. Older designs don't say, and keep counting as before.
        maybe = listed.get(p.get("name"), {}).get("water_checked") is False and w in ("very low", "low", "")
        eligible = w not in ("moderate", "high", "not rated") and not maybe  # "" = an older design without a rating
        if eligible:
            coverage += qty * each
            count += qty
        elif maybe:
            unchecked.append(p.get("name"))
        else:
            thirsty.append(p.get("name"))
        rows.append({"name": p.get("name"), "botanical_name": p.get("botanical_name", ""), "water": w,
                     "each_sqft": int(round(each)), "quantity": qty, "total_sqft": int(round(qty * each)),
                     "eligible": eligible, **({"unchecked": True} if maybe else {})})
    pct = int(round(100 * coverage / grass)) if grass else None
    checks = []
    if grass:
        checks = [
            {"label": f"At least {COVERAGE_TARGET}% plant coverage at maturity", "ok": pct >= COVERAGE_TARGET,
             "detail": f"About {pct}% of the {grass:,} sq ft converted, counting only very low and low water plants."
                       + ("" if pct >= COVERAGE_TARGET else " Add plants or choose wider-growing ones before you apply.")},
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
    if design.get("shopping") and int(design["shopping"].get("version", 1)) >= LIST_VERSION:
        return shopping(design)
    return None


def rebate_status(design):
    """v24.3: one honest line about the City rebate for the result page. "met" only when the full
    checks ran (a shopping list exists); "changes" when a check fails, even without a list (thirsty
    plants, turf); otherwise "unchecked". None when the design replaces no grass."""
    prefs = design.get("prefs") or {}
    grass = estimate.grass_sqft(prefs) if prefs.get("sqft") else 0
    if not grass:
        return None
    a = public_analysis(design)
    shop = saved_shopping(design)
    if shop is not None:
        checks = rebate({**design, "analysis": a}, shop)["checks"]
        failing = [c["label"] for c in checks if not c["ok"]]
    else:
        buy = [p for p in a.get("plants") or [] if not p.get("existing")]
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


def full_plan(design):
    shop = shopping(design)
    prefs = design.get("prefs") or {}
    before = design.get("before_key") or design.get("clean_key")
    stamp = design["pk"][7:15]
    return {
        "id": design["pk"][7:],
        "created_at": design.get("created_at"),
        "expires_at": design.get("expires_at"),
        "prefs": prefs,
        "analysis": public_analysis(design),
        "estimate": design.get("estimate") or {},
        "estimate_parts": estimate.parts(prefs, design.get("estimate")) if prefs.get("sqft") and prefs.get("style") in estimate.STYLE_RATES else [],
        "image_size": design.get("image_size"),
        "before_url": _presign(before),
        "after_url": _presign(design["design_key"]),
        "download_before": _presign(before, f"yardviz-{stamp}-before.jpg"),
        "download_after": _presign(design["design_key"], f"yardviz-{stamp}-design.jpg"),
        "shopping": shop,
        "rebate": rebate(design, shop),
    }
