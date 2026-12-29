#!/usr/bin/env python3
"""Run the same yard photos through the whole design engine and compare versions (ADR-0031).

Nothing here touches the website: no deploy, no Pass designs, no counts. It uses your AWS
CLI credentials and the Gemini key in SSM, like the worker does.

From the repo root:
    python3 scripts/run_test_set.py test-photos --label v25
    python3 scripts/run_test_set.py test-photos --label v25.1 --against v25 --copy-to /mnt/c/some/folder
    python3 scripts/run_test_set.py test-photos/craftsman.jpg --style all --label styles
    python3 scripts/run_test_set.py test-photos/craftsman.jpg --label site --website
    python3 scripts/run_test_set.py test-photos/back-yard.jpg --label back --features patio_seating

Put 6 to 8 photos in one folder and keep the set the same. Each photo gets one style, in turn
by file name, so two runs compare like with like (--style all runs all four). Choices are
filled in from the photo check as on the website; the check and the yard outlines are saved in
output/test-set/ so a rerun starts from the same facts.

Open output/test-set/LABEL/report.html to look at them. One design costs about 5 to 9 cents.
"""
import argparse
import contextlib
import hashlib
import html
import io
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
os.environ.update({
    "AWS_DEFAULT_REGION": CONTEXT["appRegion"],
    "TEXT_MODEL_ID": CONTEXT["textModelId"], "TEXT_MODEL_REGION": CONTEXT["textModelRegion"],
    "GEMINI_MODEL": CONTEXT["geminiModel"], "GEMINI_KEY_PARAM": CONTEXT["geminiKeyParameter"],
    "SEGMENT_MODEL": CONTEXT["segmentModel"],
})
sys.path.insert(0, str(ROOT / "services" / "app"))

from PIL import Image, ImageChops, ImageOps  # noqa: E402

import align  # noqa: E402
import api  # noqa: E402
import area  # noqa: E402
import estimate  # noqa: E402
import gemini  # noqa: E402
import photo_check  # noqa: E402
import worker  # noqa: E402
from options import FEATURES, STYLES, validate_prefs  # noqa: E402

OUT = ROOT / "output" / "test-set"
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
FACTS_VERSION = 13      # raise when the photo check's questions change, so saved answers aren't reused
RENDER_COST = {"gemini-3.1-flash-image": 0.067}.get(CONTEXT["geminiModel"], 0.034)   # one 1K picture, December 2026
OTHER_COST = 0.02      # the plan, the reviews and the outlines, roughly


def prepare(path):
    """The photo as the website sends it: upright, long side at most 1536 px, no EXIF."""
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    image.thumbnail((1536, 1536), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return align.prepare_base(buffer.getvalue())


def facts_for(jpeg):
    """The photo check's answers and the yard outlines, saved so every run starts from the same ones."""
    path = OUT / "facts" / (hashlib.sha256(jpeg).hexdigest()[:16] + f"-{FACTS_VERSION}.json")
    if path.exists():
        return json.loads(path.read_text())
    small = Image.open(io.BytesIO(jpeg))
    small.thumbnail((1024, 1024))
    check = photo_check.decide(photo_check.ask_model(jpeg))
    facts = {"check": check, "outlines": area.trim_to_lot(area.clean_polygons(api._outlines({"check": check}, align.to_jpeg(small, 85), gemini)), *small.size)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(facts, indent=1))
    return facts


def choices(facts, style, size, features=(), website=False):
    """Everything replaced, in this style and with these features. website: what the form on the site sends when a
    visitor only picks a style: part of the lawn, a balanced change, and a path if the photo check suggests one."""
    fill = facts["check"].get("prefill") or {}
    low, high = fill.get("sqft_low") or 0, fill.get("sqft_high") or 0
    if fill.get("area") == "front":
        low, high = area.sqft_range(facts["outlines"], *size, check=(low, high)) or (low, high)
    keep = [k for k in fill.get("keep_candidates") or [] if "lawn" not in k.lower()]
    lawn = "no_lawn" if fill.get("has_lawn") is False else \
        "replace_part" if style == "family_lawn_lite" else "replace_all"
    change = "balanced" if style == "family_lawn_lite" else "makeover"
    if website:
        lawn, change = "no_lawn" if lawn == "no_lawn" else "replace_part", "balanced"
        if fill.get("area") == "front" and fill.get("entry_walk") in ("none", "narrow"):
            features = [*features, "path_walkway"]
    where = {"back": "back", "side": "left"}.get(fill.get("area"), "front")   # v25.2: a side yard isn't a front yard
    return validate_prefs({
        "area": where,
        "sqft": round((low + high) / 2, -1) if low and high else 600, "style": style, "lawn": lawn,
        "change": change, "budget": "5k_15k",
        "sun": fill.get("sun") or "not_sure", "keep": keep, "features": list(features)}, keep)


def keep_mask(outlines, size):
    """The kept plants and existing walks as a mask, as the API builds it."""
    _areas, plants = area.split(outlines)
    walks = area.walks(outlines)
    mask = area.from_polygons([p["points"] for p in plants], *size) if plants else None
    if walks:
        paved = area.walk_mask([w["points"] for w in walks], *size)
        mask = paved if mask is None else ImageChops.lighter(mask, paved)
    return mask, {"replace": [], "keep": [p["label"] for p in plants], "walks": [w["label"] for w in walks]}


def run_one(photo, style, folder, features=(), website=False):
    base, jpeg = prepare(photo)
    name = f"{photo.stem}-{style}"
    (folder / "raw").mkdir(exist_ok=True)
    (folder / f"{photo.stem}-before.jpg").write_bytes(jpeg)
    facts = facts_for(jpeg)
    (folder / "raw" / f"{photo.stem}-facts.json").write_text(json.dumps(facts))
    if facts["check"]["verdict"] == "reject":
        return {"name": name, "photo": photo.stem, "style": style, "error": facts["check"].get("message", "not a yard")}
    prefs = choices(facts, style, base.size, features, website)
    yard = worker.yard_from(facts["outlines"], built=facts["check"].get("built"))
    prefs = worker.settled(prefs, yard)
    mask, plants = keep_mask(facts["outlines"], base.size)
    cost = estimate.compute(prefs)
    plan = worker.plan_design(jpeg, prefs, cost, facts["check"].get("summary", ""), yard=yard)
    # Keep Gemini's own pictures: changes to how they're put together can be tried on them for free.
    sent, ask = [], gemini.edit_image

    def keep_raw(*a, **k):
        raw, mime = ask(*a, **k)
        sent.append(raw)
        (folder / "raw" / f"{name}-{len(sent)}.img").write_bytes(raw)
        return raw, mime
    gemini.edit_image = keep_raw
    try:
        image, quality = worker.render_with_review(jpeg, prefs, plan, base=base, keep=mask, plants=plants, yard=yard)
    finally:
        gemini.edit_image = ask
    (folder / f"{name}.jpg").write_bytes(image)
    return {"name": name, "photo": photo.stem, "style": style, "passed": bool(quality["passed"]),
            "renders": int(quality["renders"]), "style_match": int(quality["style_match"]),
            "points": int(quality["points"]), "tries": list(quality.get("tries") or []), "new_path": plan.get("new_path") or "",
            "photo_view": plan.get("photo_view") or "", "house_seen": plan.get("house_seen"),
            "features": list(prefs["features"]),
            "moved": bool(quality.get("moved")), **{k: float(quality[k]) for k in ("edges", "covered", "old_ground", "new_paving", "lawn") if k in quality},
             "gone": list(quality.get("gone") or []), "hidden": list(quality.get("hidden") or []), "added": list(quality.get("added") or []),
            "failed": list(quality.get("failed") or []), "issues": quality.get("issues", ""), "sqft": prefs["sqft"], "estimate": [int(cost["low"]), int(cost["high"])],
            "zones": [f"{z.get('where')}: {z.get('design')}" for z in plan.get("zones") or []],
            "brief": worker.gemini_instruction(prefs, plan, plants=plants)}


def summary(results):
    done = [r for r in results if "error" not in r]
    again = [r for r in done if r["renders"] > 1]
    return {"designs": len(results), "passed": sum(r["passed"] for r in done), "errors": len(results) - len(done),
            "second_renders": len(again), "fixed_by_second": sum(r["passed"] for r in again),
            "about_usd": round(sum(r["renders"] * RENDER_COST + OTHER_COST for r in done), 2)}


def report(label, results, against=None):
    """One page: each photo, this run and (if asked) the earlier run, side by side."""
    e = html.escape
    earlier = {}
    if against:
        earlier = {r["name"]: r for r in json.loads((OUT / against / "results.json").read_text())["results"]}

    def cell(title, src, r=None):
        verdict = "" if r is None else ("<b class=ok>passed</b>" if r.get("passed") else "<b class=no>not passed</b>")
        note = "" if r is None else (f" · {r.get('renders')} render(s) · {e(', '.join(r.get('failed') or []))} {e(str(r.get('issues') or ''))[:200]}"
                                     if "error" not in r else e(str(r["error"])[:200]))
        return f'<figure><img src="{e(src)}" loading="lazy"><figcaption>{e(title)} {verdict}{note}</figcaption></figure>'
    rows = []
    for r in results:
        cells = [cell("Photo", f"{r['photo']}-before.jpg")]
        if r["name"] in earlier:
            cells.append(cell(against, f"../{against}/{r['name']}.jpg", earlier[r["name"]]))
        cells.append(cell(label, f"{r['name']}.jpg", r))
        rows.append(f"<h2>{e(r['photo'])} · {e(STYLES[r['style']]['label'])}</h2><div class=row>{''.join(cells)}</div>")
    s = summary(results)
    line = (f"{s['passed']} of {s['designs']} passed · {s['second_renders']} needed another render, which fixed "
            f"{s['fixed_by_second']} · {s['errors']} errors · about ${s['about_usd']:.2f}")
    return ("<!doctype html><meta charset=utf-8><title>Test set " + e(label) + "</title><style>body{font:15px system-ui;"
            "margin:24px;color:#222}h2{font-size:17px;margin:28px 0 8px}.row{display:flex;gap:12px}figure{margin:0;flex:1;"
            "min-width:0}img{width:100%;display:block}figcaption{font-size:13px;padding:6px 0}.ok{color:#1b7a3d}.no{color:#b3261e}"
            "</style><h1>Test set " + e(label) + "</h1><p>" + e(line) + "</p>" + "".join(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("photos", nargs="+", help="photos, or a folder of them")
    parser.add_argument("--label", required=True, help="a name for this run, such as v25")
    parser.add_argument("--against", help="an earlier run's label, to show beside this one")
    parser.add_argument("--copy-to", help="also copy the finished run into a new folder here, such as one in Downloads")
    parser.add_argument("--style", default="turns", choices=["turns", "all", *STYLES])
    parser.add_argument("--features", nargs="+", default=[], choices=list(FEATURES), help="such as patio_seating for a back yard")
    parser.add_argument("--website", action="store_true", help="the site's own default choices, as when a visitor only picks a style")
    args = parser.parse_args()
    if args.against and not (OUT / args.against / "results.json").exists():
        parser.error(f"no earlier run called {args.against}")
    photos = []
    for given in map(Path, args.photos):
        photos += sorted(p for p in given.iterdir() if p.suffix.lower() in PHOTO_TYPES) if given.is_dir() else [given]
    if not photos or any(not p.exists() for p in photos):
        parser.error("no photos found")
    folder = OUT / args.label
    folder.mkdir(parents=True, exist_ok=True)
    styles = list(STYLES)
    jobs = [(p, s) for i, p in enumerate(photos)
            for s in (styles if args.style == "all" else [styles[i % len(styles)] if args.style == "turns" else args.style])]
    print(f"{len(jobs)} designs, about ${len(jobs) * (RENDER_COST + OTHER_COST):.2f} to "
          f"${len(jobs) * (worker.MAX_RENDERS * RENDER_COST + OTHER_COST):.2f}")
    results = []
    with open(folder / "log.txt", "a") as logfile:
        for photo, style in jobs:
            started = time.time()
            try:
                with contextlib.redirect_stdout(logfile):
                    try:
                        r = run_one(photo, style, folder, args.features, args.website)
                    except gemini.GeminiTransient:          # a dropped connection or a busy moment: once more
                        time.sleep(10)
                        r = run_one(photo, style, folder, args.features, args.website)
            except Exception as err:  # noqa: BLE001 - one bad photo shouldn't stop the set
                r = {"name": f"{photo.stem}-{style}", "photo": photo.stem, "style": style,
                     "error": f"{type(err).__name__}: {err}"[:300]}
            results.append(r)
            state = "ERROR " + r["error"] if "error" in r else ("passed" if r["passed"] else "not passed: " + ", ".join(r["failed"]) + " " + r["issues"][:70])
            print(f"  {r['name']}: {state} {r.get('sqft', '?')} sq ft ({time.time() - started:.0f} s)")
            (folder / "results.json").write_text(json.dumps({"summary": summary(results), "results": results}, indent=1))
            (folder / "report.html").write_text(report(args.label, results, args.against))
    print(json.dumps(summary(results)))
    print(f"Look at them: {(folder / 'report.html').relative_to(ROOT)}")
    if args.copy_to:
        target = Path(args.copy_to) / f"results-{args.label}"
        for source in folder.rglob("*"):       # contents only: a Windows folder refuses Linux permissions
            if source.is_file():
                place = target / source.relative_to(folder)
                place.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, place)
        print(f"Copied to {target}")


if __name__ == "__main__":
    main()
