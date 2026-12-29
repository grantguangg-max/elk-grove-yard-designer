#!/usr/bin/env python3
"""Try one home at four budgets with the real design engine, from a saved photo check.

light: "Under $5k", part of the lawn. mid: "$5k-15k", planting only. big: "$15k-30k", a full makeover with a walk, a patio, a
flowering tree and lights. luxe: "$30k+", that plus stone seat walls and a fountain. Nothing is drawn unless the site's own
estimate fits the budget. Uses your AWS credentials and the Gemini key in SSM, and touches nothing on the website:

    python3 scripts/make_home_budgets.py light PHOTO.jpg FACTS.json --tries 2
"""
import argparse
import json
from pathlib import Path

from run_test_set import OTHER_COST, RENDER_COST, ROOT, STYLES, area, estimate, gemini, prepare, validate_prefs, worker

OUT = ROOT / "output" / "home-budgets"
SQFT = 470                                       # from the outlines, as in the saved designs of this home
LIGHT_SQFT = {"california_native": 450, "modern_low_maintenance": 320}     # these cost more per square foot, so they do less
BUSH = "large bush near the garage corner"       # half dead in the photo: only the bigger versions replace it
WALL = ("The one new tree stands where the old bush was, close against the plain wall between the front door and the garage. Its "
        "crown stays on that wall: no branch reaches in front of the garage door or the front door, and none stands by the driveway.")
# Not on the site's form, so its estimate doesn't know them. Ballparks from published prices, December 2026 (see the ADR).
EXTRAS = {"stone seat walls, about 45 ft long and 1.5 ft high": (3400, 10200), "stone fountain": (1500, 5000)}

# What the $30k+ version is built of, per style: (note for the plan, walls, fountain, walk, seating, end).
LUXE = {
    "pollinator_cottage": (
        "Curved flagstone walk to porch. Low curved stone seat walls. Stone patio, two chairs, left. Focal point: stone urn "
        "fountain. Slim redbud by the door. Layered blooms, warm lights.",
        "low, curved walls of stacked natural stone with a smooth stone cap", "large stone urn fountain with running water",
        "flagstone walk", "flagstone patio", "The redbud is covered in pink flowers."),
    "california_native": (
        "Curved flagstone walk to porch. Low curved fieldstone seat walls. Stone patio, two chairs, left. Focal point: bubbling "
        "rock fountain. Slim redbud by the door. Native blooms, warm lights.",
        "low, curved walls of stacked golden fieldstone with a flat stone cap",
        "large natural rock fountain with water bubbling out of its top into a bed of river pebbles",
        "flagstone walk", "flagstone patio", "The redbud is covered in pink flowers. Orange poppies and blue sage bloom in drifts."),
    "modern_low_maintenance": (
        "Straight walk of large pavers to porch. Low straight stone seat walls. Paver patio, two chairs, left. Focal point: dark "
        "stone fountain. Slim olive tree by the door. Agaves, warm lights.",
        "low, straight walls of pale smooth-cut stone with sharp edges and a flat cap", "tall, square, dark stone fountain with "
        "water running down its sides", "walk of large pavers", "patio of the same large pavers",
        "Big silver-blue agaves and grasses stand in crisp rows in dark gravel."),
    "family_lawn_lite": (
        "Curved flagstone walk to porch. Low curved stone seat walls. Stone patio, two chairs, left. Focal point: stone fountain. "
        "Slim redbud by the door. Flower borders, small neat lawn at right.",
        "low, curved walls of stacked natural stone with a smooth stone cap", "round, two-tier stone fountain with running water",
        "flagstone walk", "flagstone patio", "The redbud is covered in pink flowers. The small lawn at the right is thick, green and "
        "neatly edged."),
}


def built(style):
    _note, walls, fountain, walk, patio, end = LUXE[style]
    return (f"Part of this design, each one clearly visible and not hidden behind plants: two {walls}, about 18 inches high, one along "
            f"each side of the new {walk}, both fully inside the beds and well clear of the driveway; a {fountain} as the focal point "
            f"beside the walk; a {patio} with two chairs at the left; warm lights glowing along the walls and the walk. The low plants "
            f"in front of the walls stay under 12 inches. {end}")


STYLE = {       # the words that differ per style: low plants, the bigger version's plants
    "california_native": ("poppies, sage and native grasses", "Drifts of poppies, sage and native grasses"),
    "modern_low_maintenance": ("agaves and grasses in crisp rows", "Bold blocks of big agaves and grasses in gravel"),
    "pollinator_cottage": ("low blooms", "Tall-to-low layers in full bloom"),
    "family_lawn_lite": ("low flowers", "Flower borders in full bloom, small neat lawn at right"),
}


def version(name, style):
    """(choices, plants to replace, note, extras) for a version of this home in this style."""
    low, full = STYLE[style]
    lawn = "replace_part" if style == "family_lawn_lite" else "replace_all"
    if name == "light":
        return ({"change": "refresh", "lawn": "replace_part", "features": [], "budget": "under_5k", "sqft": LIGHT_SQFT.get(style, SQFT)},
                (), f"One wide, curved bed at the left and front of the lawn, thick with {low}. A smaller, neat lawn stays. No tree, "
                "path, stones, patio or lights.", {})
    if name == "mid":
        return ({"change": "balanced", "lawn": lawn, "features": [], "budget": "5k_15k"}, (),
                f"The whole lawn becomes {low} and low shrubs in gravel. No walls, patio, path, tree, boulders or lights.", {})
    if name == "big":
        if style == "modern_low_maintenance":        # a patio as well would go past $30,000
            return ({"change": "makeover", "lawn": lawn, "features": ["path_walkway", "lighting", "shade_tree"], "budget": "15k_30k"},
                    (BUSH,), f"Walk of large pavers, sidewalk to porch. {full}. One slim olive tree at the wall by the door. "
                    "Path lights. No patio, walls or boulders.", {})
        return ({"change": "makeover", "lawn": lawn, "features": ["patio_seating", "path_walkway", "lighting", "shade_tree"],
                 "budget": "15k_30k"}, (BUSH,),
                f"Flagstone walk, sidewalk to porch. Small stone patio, two chairs, left. Slim redbud by the door. {full}. "
                "Path lights. No boulders.", {})
    return ({"change": "makeover", "lawn": lawn, "budget": "over_30k",
             "features": ["patio_seating", "path_walkway", "lighting", "shade_tree", "drip_irrigation"]}, (BUSH,),
            LUXE[style][0], EXTRAS)


VERSIONS = ("light", "mid", "big", "luxe")
assert all(len(version(v, s)[2]) <= 200 for v in VERSIONS for s in STYLE), "the site cuts longer notes"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", choices=VERSIONS)
    parser.add_argument("photo", type=Path)
    parser.add_argument("facts", type=Path)
    parser.add_argument("--style", choices=list(STYLES), default="pollinator_cottage")
    parser.add_argument("--tries", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--dry", action="store_true", help="only print the choices and the estimate")
    args = parser.parse_args()
    worker.MAX_RENDERS = args.tries
    facts = json.loads(args.facts.read_text())
    outlines, fill = facts["outlines"], facts["check"]["prefill"]
    picked, redo, note, extras = version(args.version, args.style)
    keep = [k for k in fill["keep_candidates"] if "lawn" not in k.lower() and not (redo and "shrub" in k.lower())]
    prefs = validate_prefs({"area": "front", "style": args.style, "sqft": SQFT, "sun": fill["sun"], "keep": keep, "notes": note,
                            **picked}, keep)
    if args.version == "light":
        prefs["budget_fit"] = True
    yard = worker.yard_from(outlines, replace_labels=redo)
    prefs = worker.settled(prefs, yard)
    cost = estimate.compute(prefs)
    for low, high in extras.values():
        cost = {**cost, "low": cost["low"] + low, "high": cost["high"] + high}
    cost["low"], cost["high"] = estimate._round(cost["low"]), estimate._round(cost["high"])
    print(args.version, args.style, f"${cost['low']:,}-${cost['high']:,}", cost["budget_status"], f"{cost['planted_sqft']} sq ft planted")
    if cost["budget_status"] not in ("within", ""):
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
    if redo:
        plan["tree_rule"] = WALL
    if extras:       # the site's rule against walls and other new things would take out what this version asks for
        plan["tree_rule"] = WALL + " " + built(args.style)
        worker.nothing_else = lambda _prefs: "Add no fences, tables, loose boulders, signs, people, cars or text."
    image, quality = worker.render_with_review(jpeg, prefs, plan, base=base, plants=plants, yard=yard)
    (OUT / f"{name}-from-try{first + 1}.jpg").write_bytes(image)
    (OUT / f"{name}-from-try{first + 1}.json").write_text(json.dumps(
        {"estimate": [cost["low"], cost["high"]], "plan": worker.public_plan(plan, prefs),
         "brief": worker.gemini_instruction(prefs, plan, plants=plants), "quality": quality}, indent=1, default=str))
    print("passed" if quality.get("passed") else "NOT passed", f"{len(sent)} drawings, about ${len(sent) * RENDER_COST + OTHER_COST:.2f}")


if __name__ == "__main__":
    main()
