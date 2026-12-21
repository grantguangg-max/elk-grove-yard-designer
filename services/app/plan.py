"""Project Pass extras (ADR-0016): DIY shopping list, printable plan, rebate pack.

The shopping list (quantities, container sizes, mature widths, materials) is
written by Claude Haiku the first time a Pass holder opens a design's plan, from
the design's own plan text, then saved on the design so it's made only once.
The rebate figures are arithmetic from the design's size and lawn choice.
"""
import json
import math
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


def shopping(design):
    """The design's shopping list, made on first use and saved."""
    if design.get("shopping") and int(design["shopping"].get("version", 1)) >= LIST_VERSION:
        return design["shopping"]
    names = [p.get("name") for p in (design.get("analysis") or {}).get("plants") or [] if p.get("name")]
    if not names:
        return {"plants": [], "materials": [], "tips": []}
    raw = ai.ask_json([], SYSTEM, _question(design), max_tokens=1200, temperature=0.2)
    result = _clean(raw, names)
    result["generated_at"] = now()
    result["version"] = LIST_VERSION
    table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET shopping = :s",
                        ExpressionAttributeValues={":s": json.loads(json.dumps(result), parse_float=Decimal)})
    log("shopping_list_made", design=design["pk"][7:], plants=len(result["plants"]))
    return result


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def rebate(design, shop):
    """Rough City of Sacramento rebate figures and the City's project checks (the City decides)."""
    prefs = design.get("prefs") or {}
    grass = estimate.grass_sqft(prefs) if prefs.get("sqft") else 0
    water = {p.get("name"): p.get("water", "") for p in (design.get("analysis") or {}).get("plants") or []}
    rows, coverage, count, thirsty = [], 0.0, 0, []
    for p in shop.get("plants") or []:
        qty = int(_num(p.get("quantity")))
        each = math.pi * (_num(p.get("mature_width_ft")) / 2) ** 2
        w = water.get(p.get("name"), "")
        eligible = w != "moderate"
        if eligible:
            coverage += qty * each
            count += qty
        else:
            thirsty.append(p.get("name"))
        rows.append({"name": p.get("name"), "botanical_name": p.get("botanical_name", ""), "water": w,
                     "each_sqft": int(round(each)), "quantity": qty, "total_sqft": int(round(qty * each)), "eligible": eligible})
    pct = int(round(100 * coverage / grass)) if grass else None
    checks = []
    if grass:
        checks = [
            {"label": f"At least {COVERAGE_TARGET}% plant coverage at maturity", "ok": pct >= COVERAGE_TARGET,
             "detail": f"About {pct}% of the {grass:,} sq ft converted, counting only very low and low water plants."
                       + ("" if pct >= COVERAGE_TARGET else " Add plants or choose wider-growing ones before you apply.")},
            {"label": "At least 5 plants", "ok": count >= 5, "detail": f"{count} eligible plants on the list."},
            {"label": "Only very low or low water plants", "ok": not thirsty,
             "detail": "All plants on the list are very low or low water." if not thirsty else
                       "Swap these moderate-water plants, which aren't eligible: " + ", ".join(thirsty) + "."},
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
        "analysis": design.get("analysis") or {},
        "estimate": design.get("estimate") or {},
        "estimate_parts": estimate.parts(prefs) if prefs.get("sqft") and prefs.get("style") in estimate.STYLE_RATES else [],
        "image_size": design.get("image_size"),
        "before_url": _presign(before),
        "after_url": _presign(design["design_key"]),
        "download_before": _presign(before, f"yardviz-{stamp}-before.jpg"),
        "download_after": _presign(design["design_key"], f"yardviz-{stamp}-design.jpg"),
        "shopping": shop,
        "rebate": rebate(design, shop),
    }
