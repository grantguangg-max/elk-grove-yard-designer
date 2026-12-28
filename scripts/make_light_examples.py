#!/usr/bin/env python3
"""Make the sample yard's "Under $5k" pictures with the real design engine (ADR-0040).

One per style: a refresh of about 230 sq ft (the strip by the curb and the low shrubs along the bed), which the site's own
estimate prices at $5,000 at most. The tall shrubs, the trees and all paving stay. Like run_test_set.py it uses your AWS
credentials and the Gemini key in SSM, and touches nothing on the website:

    python3 scripts/make_light_examples.py                     # all four styles, 22 to 45 cents
    python3 scripts/make_light_examples.py --style pollinator_cottage

Pictures, every try and the plans go to output/light-examples/. Look at each one by eye, then copy the good ones to
web/examples/light-STYLE.jpg and run scripts/make_demo.py.
"""
import argparse
import json

from run_test_set import OTHER_COST, RENDER_COST, ROOT, STYLES, area, estimate, gemini, prepare, validate_prefs, worker

from make_demo import LIGHT

OUT = ROOT / "output" / "light-examples"
MAX_DRAWINGS = 11          # over the whole run, whatever happens
REDO = "Low shrubs along the bed"
NOTE = ("Small first phase: replace all the groundcover in the curb strip and the low shrubs at the front of the bed. Keep the other "
        "plants. Low plants and mulch only: no tree, wall, path, stones or turf.")
assert len(NOTE) <= 200, "the site cuts longer notes"


def prefs_for(style, fill):
    keep = [k for k in fill["keep_candidates"] if "shrub" not in k.lower()]       # the outlines name which shrubs stay
    return {**validate_prefs({"area": "front", "style": style, "sun": fill["sun"], "keep": keep, "notes": NOTE, **LIGHT}, keep),
            "budget_fit": True}


def make(style, base, jpeg, check):
    outlines = check["area_suggestion"]
    yard = worker.yard_from(outlines, replace_labels=[REDO])
    prefs = worker.settled(prefs_for(style, check["prefill"]), yard)
    cost = estimate.compute(prefs)
    if cost["budget_status"] != "within":
        raise SystemExit(f"{style} costs {cost['low']}-{cost['high']}: not under $5,000")
    _areas, found = area.split(outlines)
    plants = {"replace": [REDO], "keep": [p["label"] for p in found if p["label"] != REDO], "walks": []}
    plan = worker.plan_design(jpeg, prefs, cost, check["summary"], yard=yard)
    image, quality = worker.render_with_review(jpeg, prefs, plan, base=base, plants=plants, yard=yard)
    (OUT / f"light-{style}.jpg").write_bytes(image)
    return {"style": style, "estimate": [cost["low"], cost["high"]], "plan": worker.public_plan(plan, prefs),
            "brief": worker.gemini_instruction(prefs, plan, plants=plants), "quality": quality}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--style", choices=list(STYLES))
    parser.add_argument("--drawings", type=int, default=MAX_DRAWINGS, help="stop after this many")
    args = parser.parse_args()
    chosen, limit = args.style, args.drawings
    OUT.mkdir(parents=True, exist_ok=True)
    base, jpeg = prepare(ROOT / "samples" / "sample-yard.jpg")
    check = json.loads((ROOT / "samples" / "sample-yard.json").read_text())
    drawn, ask, now = [], gemini.edit_image, ""

    def counted(*args, **kwargs):
        if len(drawn) >= limit:
            raise SystemExit("stopped: the drawings this run may pay for are used up")
        drawn.append(now)
        raw, mime = ask(*args, **kwargs)
        (OUT / f"{now}-try{drawn.count(now)}.jpg").write_bytes(raw)
        return raw, mime
    gemini.edit_image = counted
    results = []
    for now in [chosen] if chosen else list(STYLES):
        try:
            r = make(now, base, jpeg, check)
        except Exception as err:  # noqa: BLE001 - the other styles can still be made
            r = {"style": now, "error": f"{type(err).__name__}: {err}"[:300]}
        results.append(r)
        (OUT / "results.json").write_text(json.dumps(results, indent=1, default=str))
        print(now, r.get("error") or ("passed" if r["quality"].get("passed") else "NOT passed"))
    print(f"{len(drawn)} drawings, about ${len(drawn) * RENDER_COST + len(results) * OTHER_COST:.2f}")


if __name__ == "__main__":
    main()
