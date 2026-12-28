#!/usr/bin/env python3
"""Make the sample yard's budget pictures with the real design engine (ADR-0040, ADR-0041).

light: "Under $5k", a refresh of about 230 sq ft (the strip by the curb and the low shrubs along the bed).
mid: "$5k-15k", new low planting and a simple walk on about 500 sq ft; both shrubs by the porch stay.
big: "$15k-30k", a full makeover with a walk, lighting and a seating patio.

The site's own estimate has to fit the budget, or nothing is drawn. The tall shrub, the street trees and all paving stay. Like
run_test_set.py it uses your AWS credentials and the Gemini key in SSM, and touches nothing on the website:

    python3 scripts/make_budget_examples.py big                          # all four styles, 22 to 45 cents
    python3 scripts/make_budget_examples.py light --style pollinator_cottage

Pictures, every try and the plans go to output/budget-examples/. Look at each one by eye, then copy the good ones to
web/examples/VERSION-STYLE.jpg and run scripts/make_demo.py.
"""
import argparse
import json

from run_test_set import OTHER_COST, RENDER_COST, ROOT, STYLES, area, estimate, gemini, prepare, validate_prefs, worker

from make_demo import BIG, BIG_FEATURES, light_choices, mid_choices

OUT = ROOT / "output" / "budget-examples"
MAX_DRAWINGS = 11          # over the whole run, whatever happens
LOW, DOOR = "Low shrubs along the bed", "Shrub by the front door"
REDO = {"light": [LOW], "mid": [LOW], "big": [LOW, DOOR]}
PATIO_NOTE = ("New walk from the sidewalk to the porch. Right of it, a small paved patio in the front bed with two chairs, low plants "
              "around it. Low path lights. No tree, wall or arbor.")
NOTES = {
    "light": ("Small first phase: replace all the groundcover in the curb strip and the low shrubs at the front of the bed. Keep the "
              "other plants. Low plants and mulch only: no tree, wall, path, stones or turf."),
    "mid": ("New plain walk, sidewalk to porch. Replace all low shrubs and curb strip groundcover: low plants, mulch. Keep "
            "both porch shrubs, driveway clear. No tree, wall, arbor, boulders, pots, patio, lights."),
    "big": PATIO_NOTE,
    "modern": ("New walk of large pavers from the sidewalk to the porch, low path lights beside it, big agaves and boulders in "
               "gravel. No patio, tree, wall or arbor."),
}
assert all(len(n) <= 200 for n in NOTES.values()), "the site cuts longer notes"


def prefs_for(version, style, fill):
    keep = [k for k in fill["keep_candidates"] if "shrub" not in k.lower()]       # the outlines name which shrubs stay
    choices = {"light": light_choices(style), "mid": mid_choices(style), "big": {**BIG, "features": BIG_FEATURES[style]}}[version]
    note = NOTES["modern" if version == "big" and "patio_seating" not in choices["features"] else version]
    prefs = validate_prefs({"area": "front", "style": style, "sun": fill["sun"], "keep": keep, "notes": note, **choices}, keep)
    return prefs if version == "big" else {**prefs, "budget_fit": True}


def make(version, style, base, jpeg, check):
    outlines, redo = check["area_suggestion"], REDO[version]
    yard = worker.yard_from(outlines, replace_labels=redo)
    prefs = worker.settled(prefs_for(version, style, check["prefill"]), yard)
    cost = estimate.compute(prefs)
    if cost["budget_status"] != "within":
        raise SystemExit(f"{style} costs {cost['low']}-{cost['high']}: over the budget")
    _areas, found = area.split(outlines)
    plants = {"replace": redo, "keep": [p["label"] for p in found if p["label"] not in redo], "walks": []}
    plan = worker.plan_design(jpeg, prefs, cost, check["summary"], yard=yard)
    image, quality = worker.render_with_review(jpeg, prefs, plan, base=base, plants=plants, yard=yard)
    (OUT / f"{version}-{style}.jpg").write_bytes(image)
    return {"style": style, "estimate": [cost["low"], cost["high"]], "plan": worker.public_plan(plan, prefs),
            "brief": worker.gemini_instruction(prefs, plan, plants=plants), "quality": quality}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", choices=list(REDO))
    parser.add_argument("--style", choices=list(STYLES))
    parser.add_argument("--tries", type=int, choices=(1, 2, 3), default=worker.MAX_RENDERS, help="drawings per style at most")
    parser.add_argument("--drawings", type=int, default=MAX_DRAWINGS, help="stop after this many")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    worker.MAX_RENDERS = args.tries
    base, jpeg = prepare(ROOT / "samples" / "sample-yard.jpg")
    check = json.loads((ROOT / "samples" / "sample-yard.json").read_text())
    drawn, ask, now = [], gemini.edit_image, ""

    def counted(*a, **k):
        if len(drawn) >= args.drawings:
            raise SystemExit("stopped: the drawings this run may pay for are used up")
        drawn.append(now)
        raw, mime = ask(*a, **k)
        (OUT / f"{args.version}-{now}-try{drawn.count(now)}.jpg").write_bytes(raw)
        return raw, mime
    gemini.edit_image = counted
    results = []
    for now in [args.style] if args.style else list(STYLES):
        try:
            r = make(args.version, now, base, jpeg, check)
        except Exception as err:  # noqa: BLE001 - the other styles can still be made
            r = {"style": now, "error": f"{type(err).__name__}: {err}"[:300]}
        results.append(r)
        (OUT / f"{args.version}-results.json").write_text(json.dumps(results, indent=1, default=str))
        print(now, r.get("error") or ("passed" if r["quality"].get("passed") else "NOT passed"), len(drawn), "drawings so far")
    print(f"{len(drawn)} drawings, about ${len(drawn) * RENDER_COST + len(results) * OTHER_COST:.2f}")


if __name__ == "__main__":
    main()
