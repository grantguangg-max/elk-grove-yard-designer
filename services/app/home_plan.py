"""The whole-home plan (Project Pass, ADR-0021): every area's picked views in one
plan, costed by view, area and home, with one shopping list and the lawn rebate
counted once for the property.

It's arithmetic on what each picked design already has: its estimate, its
shopping list and its rebate figures. The only model calls are the shopping
lists of picks whose own plan was never opened. Those are made once and saved,
the same as opening that design's plan, up to four at a time in parallel so the
page stays inside the API's 28-second limit; any still missing are listed as
pending and the page asks again.
"""
import os
from concurrent.futures import ThreadPoolExecutor, wait

import homes
import plan
from common import client, log, now

MAKE_PER_REQUEST = 4
MAKE_WAIT = 18  # seconds
MAX_QUOTE_VIEWS = 6  # photos attached to a whole-home quote request (2 images each)


def make_lists(designs):
    """Make missing shopping lists, up to four at once. The model calls run in
    threads; saving stays on this thread (boto3 resources aren't thread-safe).
    Returns how many were made."""
    todo = designs[:MAKE_PER_REQUEST]
    if not todo:
        return 0
    client("bedrock-runtime", os.environ.get("TEXT_MODEL_REGION"))  # one shared client, made before the threads
    pool = ThreadPoolExecutor(max_workers=len(todo))
    futures = {pool.submit(plan.make_list, d): d for d in todo}
    done, _ = wait(futures, timeout=MAKE_WAIT)
    pool.shutdown(wait=False, cancel_futures=True)
    made = 0
    for future in done:
        design = futures[future]
        try:
            design["shopping"] = plan.save_list(design, future.result())
            made += 1
        except Exception as err:  # noqa: BLE001 - one list failing shouldn't stop the plan
            log("home_plan_list_error", design=design["pk"][7:15], error=type(err).__name__)
    log("home_plan_lists", asked=len(todo), made=made)
    return made


def _int(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def picked_views(home, picks):
    """[(area id, area, view, design)] for every view with a finished pick, in order."""
    out = []
    for aid, area in homes.ordered(home):
        for view in homes.views_of(area):
            design = picks.get(view["pick"]) if view["pick"] else None
            if design:
                out.append((aid, area, view, design))
    return out


def view_name(area, view, count):
    """'Front yard' for a one-view area; 'Front yard · Left of the driveway' otherwise."""
    if count < 2:
        return area.get("label", "")
    return f"{area.get('label', '')} · {view['label'] or 'First view'}"


def build(home, picks, presign):
    rows = picked_views(home, picks)
    per_area = {}
    for aid, area, view, design in rows:
        per_area.setdefault(aid, (area, []))[1].append((view, design))

    areas, shop, mats, rebate_areas = [], {}, {}, []
    thirsty, unchecked, turf, pending = [], [], [], []
    total_low = total_high = total_sqft = total_grass = 0
    for aid, (area, views) in per_area.items():
        label = area.get("label", "")
        out_views, plant_rows = [], {}
        a_low = a_high = a_sqft = a_grass = a_cover = a_count = 0
        for view, design in views:
            prefs = design.get("prefs") or {}
            sized, est = plan.costed(design)            # a front yard measured with a tape counts at that size here too (ADR-0076)
            analysis = design.get("analysis") or {}
            ready = plan.has_list(design)
            # v24.3: a list saved earlier may name a plant the design keeps; it's left off.
            list_ = (plan.saved_shopping(design) if ready else None) or {"plants": [], "materials": []}
            if not ready:
                pending.append(view_name(area, view, len(views)))
            reb = plan.rebate({**design, "prefs": sized}, list_) if prefs.get("sqft") else {"grass_sqft": 0, "coverage_sqft": 0, "worksheet": []}
            low, high = _int(est.get("low")), _int(est.get("high"))
            a_low, a_high = a_low + low, a_high + high
            a_sqft += _int(prefs.get("sqft"))
            a_grass += _int(reb.get("grass_sqft"))
            a_cover += _int(reb.get("coverage_sqft"))
            a_count += sum(_int(w.get("quantity")) for w in reb.get("worksheet") or [] if w.get("eligible") and not w.get("seed"))
            for w in reb.get("worksheet") or []:
                if (w.get("unchecked") or w.get("thirsty")) and w.get("name"):
                    (unchecked if w.get("unchecked") else thirsty).append(w["name"])
            if "synthetic_turf" in (prefs.get("features") or []):
                turf.append(view_name(area, view, len(views)))
            water = {p.get("name"): p.get("water", "") for p in analysis.get("plants") or []}
            for p in list_.get("plants") or []:
                name, qty = str(p.get("name", "")), _int(p.get("quantity"))
                row = plant_rows.setdefault(name.lower(), {"name": name, "by_view": {}, "total": 0})
                row["by_view"][view["id"]] = row["by_view"].get(view["id"], 0) + qty
                row["total"] += qty
                key = (name.lower(), str(p.get("container", "")))
                item = shop.setdefault(key, {"name": name, "botanical_name": p.get("botanical_name", ""),
                                             "container": p.get("container", ""), "quantity": 0,
                                             "water": water.get(name, ""), "where": []})
                item["quantity"] += qty
                if label not in item["where"]:
                    item["where"].append(label)
            for m in list_.get("materials") or []:
                key = (str(m.get("item", "")).lower(), str(m.get("unit", "")).lower())
                item = mats.setdefault(key, {"item": m.get("item", ""), "unit": m.get("unit", ""), "quantity": 0.0,
                                             "where": []})
                item["quantity"] = round(item["quantity"] + float(m.get("quantity") or 0), 1)
                if label not in item["where"]:
                    item["where"].append(label)
            before = design.get("before_key") or design.get("clean_key")
            out_views.append({
                "id": view["id"], "label": view["label"], "design_id": design["pk"][7:],
                "style": (prefs.get("labels") or {}).get("style", ""), "sqft": _int(prefs.get("sqft")),
                "low": low, "high": high, "grass_sqft": _int(reb.get("grass_sqft")),
                **({"measured_sqft": _int(est.get("planted_sqft")), "photo_low": _int(est.get("photo_low")), "photo_high": _int(est.get("photo_high"))}
                   if est.get("measured") else {}),
                "summary": analysis.get("design_summary", ""),
                "materials": [str(x) for x in analysis.get("materials") or []][:5],
                "after_url": presign(design["design_key"]) if design.get("design_key") else None,
                "before_url": presign(before) if before else None,
            })
        total_low, total_high = total_low + a_low, total_high + a_high
        total_sqft, total_grass = total_sqft + a_sqft, total_grass + a_grass
        if a_grass:
            pct = int(round(100 * a_cover / a_grass))
            rebate_areas.append({"label": label, "grass_sqft": a_grass, "coverage_sqft": a_cover, "coverage_pct": pct,
                                 "plants": a_count, "ok": pct >= plan.COVERAGE_TARGET and a_count >= 5})
        areas.append({
            "id": aid, "label": label, "kind": area.get("kind", homes.kind_of(aid)),
            "connects_to": [((home.get("areas") or {}).get(c) or {}).get("label", "") for c in homes.connects_to(aid, home)
                            if c in per_area],
            "views": out_views, "low": a_low, "high": a_high, "sqft": a_sqft,
            "plants": sorted(plant_rows.values(), key=lambda r: (-r["total"], r["name"])),
        })

    estimate = min(plan.REBATE_CAP, int(total_grass * plan.REBATE_RATE))
    checks = []
    if total_grass:
        checks = [
            {"label": f"At least {plan.COVERAGE_TARGET}% plant coverage at maturity in each area, and 5 plants",
             "ok": all(a["ok"] for a in rebate_areas),
             "detail": "; ".join(f"{a['label']}: about {a['coverage_pct']}% of {a['grass_sqft']:,} sq ft, "
                                 f"{a['plants']} eligible plants" for a in rebate_areas) + ". Only plants that stand where the grass is now count."},
            {"label": "Only very low or low water plants", "ok": not thirsty and not unchecked,
             "detail": plan.water_detail(list(dict.fromkeys(thirsty)), list(dict.fromkeys(unchecked)))},
            {"label": "No artificial turf", "ok": not turf,
             "detail": "None of these designs has artificial turf." if not turf else
                       "Artificial turf doesn't qualify: " + ", ".join(turf) + "."},
        ]
    started = {a["id"] for a in areas}
    return {
        "id": home["pk"][5:], "name": home.get("name", "My home"), "made_at": now(),
        "areas": areas,
        "not_started": [a.get("label", "") for aid, a in homes.ordered(home) if aid not in started],
        "total": {"low": total_low, "high": total_high, "sqft": total_sqft, "areas": len(areas), "views": len(rows)},
        "shopping": sorted(shop.values(), key=lambda r: (-r["quantity"], r["name"])),
        "materials": list(mats.values()),
        "rebate": {"grass_sqft": total_grass, "estimate": estimate, "capped": total_grass * plan.REBATE_RATE > plan.REBATE_CAP,
                   "rate": plan.REBATE_RATE, "cap": plan.REBATE_CAP, "coverage_target": plan.COVERAGE_TARGET,
                   "areas": rebate_areas, "checks": checks},
        "pending": pending,
        "quote_at": _int(home.get("quote_at")) or None,
    }


def quote_views(home, picks):
    """The picked views to send in a whole-home quote request: [(name, design)], at most six."""
    rows = picked_views(home, picks)
    counts = {}
    for aid, _a, _v, _d in rows:
        counts[aid] = counts.get(aid, 0) + 1
    return [(view_name(area, view, counts[aid]), design) for aid, area, view, design in rows][:MAX_QUOTE_VIEWS], len(rows)
