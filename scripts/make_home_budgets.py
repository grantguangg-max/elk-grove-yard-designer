#!/usr/bin/env python3
"""Try one home at three budgets with the real design engine, from a saved photo check.

light: "Under $5k", part of the lawn. big: "$15k-30k", a full makeover with a walk, a patio, a flowering tree and lights.
The middle picture of the stucco home exists already (a full makeover without extras, $5,000-$11,500). Nothing is drawn unless
the site's own estimate fits the budget. Uses your AWS credentials and the Gemini key in SSM, and touches nothing on the website:

    python3 scripts/make_home_budgets.py light PHOTO.jpg FACTS.json --tries 2
"""
import argparse
import json
from pathlib import Path

from run_test_set import OTHER_COST, RENDER_COST, ROOT, STYLES, area, estimate, gemini, prepare, validate_prefs, worker

OUT = ROOT / "output" / "home-budgets"
SQFT = 470                                       # from the outlines, as in the saved designs of this home
BUSH = "large bush near the garage corner"       # half dead in the photo: only the big version replaces it
VERSIONS = {
    "light": ({"change": "refresh", "lawn": "replace_part", "features": [], "budget": "under_5k"}, (),
              "One wide, curved flower bed along the sidewalk and the driveway edge, thick with low blooms. A smaller, neat lawn "
              "stays behind it. No tree, path, stones, patio or lights."),
    "big": ({"change": "makeover", "lawn": "replace_all", "budget": "15k_30k",
             "features": ["patio_seating", "path_walkway", "lighting", "shade_tree"]}, (BUSH,),
            "Stone walk from sidewalk to porch. Small stone patio, two chairs, left in the big tree's shade. Young redbud in pink "
            "bloom replaces the garage bush. Tall-to-low layers in full bloom, path lights."),
}
assert all(len(note) <= 200 for _c, _r, note in VERSIONS.values()), "the site cuts longer notes"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", choices=list(VERSIONS))
    parser.add_argument("photo", type=Path)
    parser.add_argument("facts", type=Path)
    parser.add_argument("--style", choices=list(STYLES), default="pollinator_cottage")
    parser.add_argument("--tries", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--dry", action="store_true", help="only print the choices and the estimate")
    args = parser.parse_args()
    worker.MAX_RENDERS = args.tries
    facts = json.loads(args.facts.read_text())
    outlines, fill = facts["outlines"], facts["check"]["prefill"]
    picked, redo, note = VERSIONS[args.version]
    keep = [k for k in fill["keep_candidates"] if "lawn" not in k.lower() and not (redo and "shrub" in k.lower())]
    prefs = validate_prefs({"area": "front", "style": args.style, "sqft": SQFT, "sun": fill["sun"], "keep": keep, "notes": note,
                            **picked}, keep)
    if args.version == "light":
        prefs["budget_fit"] = True
    yard = worker.yard_from(outlines, replace_labels=redo)
    prefs = worker.settled(prefs, yard)
    cost = estimate.compute(prefs)
    print(args.version, args.style, f"${cost['low']:,}-${cost['high']:,}", cost["budget_status"], f"{cost['planted_sqft']} sq ft planted")
    if cost["budget_status"] != "within":
        raise SystemExit("over the budget: nothing drawn")
    if args.dry:
        return print(json.dumps(prefs, indent=1, default=str))
    OUT.mkdir(parents=True, exist_ok=True)
    base, jpeg = prepare(args.photo)
    name, sent, ask = f"{args.version}-{args.style}", [], gemini.edit_image
    first = len(list(OUT.glob(f"{name}-try*.jpg")))

    def keep_raw(*a, **k):
        raw, mime = ask(*a, **k)
        sent.append(raw)
        (OUT / f"{name}-try{first + len(sent)}.jpg").write_bytes(raw)
        return raw, mime
    gemini.edit_image = keep_raw
    _areas, found = area.split(outlines)
    plants = {"replace": list(redo), "keep": [p["label"] for p in found if p["label"] not in redo],
              "walks": [w["label"] for w in area.walks(outlines)]}
    plan = worker.plan_design(jpeg, prefs, cost, facts["check"]["summary"], yard=yard)
    image, quality = worker.render_with_review(jpeg, prefs, plan, base=base, plants=plants, yard=yard)
    (OUT / f"{name}-from-try{first + 1}.jpg").write_bytes(image)
    (OUT / f"{name}-from-try{first + 1}.json").write_text(json.dumps(
        {"estimate": [cost["low"], cost["high"]], "plan": worker.public_plan(plan, prefs),
         "brief": worker.gemini_instruction(prefs, plan, plants=plants), "quality": quality}, indent=1, default=str))
    print("passed" if quality.get("passed") else "NOT passed", f"{len(sent)} drawings, about ${len(sent) * RENDER_COST + OTHER_COST:.2f}")


if __name__ == "__main__":
    main()
