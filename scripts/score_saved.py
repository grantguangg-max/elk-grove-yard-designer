"""Score drawings that the test set already made, without drawing anything new (ADR-0034).

  python3 scripts/score_saved.py output/test-set/v26.7-1 output/test-set/v26.7-2 --website [--repeat 2]

Every saved drawing (raw/NAME-1.img, NAME-2.img, ...) goes through the same measurements and the same review as on
the site, so the checks can be compared with a verdict by eye. Costs about one and a half cents for each drawing and repeat.
Prints one line for each and writes scores.json in the first folder.
"""
import argparse
import concurrent.futures
import json
from pathlib import Path

from run_test_set import align, choices, keep_mask, worker


def score_one(folder, result, raw, website):
    facts = json.loads((folder / "raw" / f"{result['photo']}-facts.json").read_text())
    base, jpeg = align.prepare_base((folder / f"{result['photo']}-before.jpg").read_bytes())
    yard = worker.yard_from(facts["outlines"], built=facts["check"].get("built"))
    prefs = worker.settled(choices(facts, result["style"], base.size, features=result.get("features") or (), website=website), yard)
    _mask, plants = keep_mask(facts["outlines"], base.size)
    zones = [dict(zip(("where", "design"), z.split(": ", 1))) for z in result.get("zones") or [] if ": " in z]
    plan = {"zones": zones, "new_path": result.get("new_path") or ""}
    data = raw.read_bytes()
    image, fit = align.match_to(base, data)
    image, _fit, found = worker._faithful(base, data, image, fit, prefs, plants, yard, plan)
    r = worker.judge(jpeg, image, prefs, plan, plants, yard, found)
    return {"run": folder.name, "drawing": raw.name, "passed": worker.passed(r), "rules_broken": worker.broken_rules(r),
            "points": worker.points(r), "failed": worker.failed_checks(r), "gone": r.get("gone") or [], "hidden": r.get("hidden") or [],
            "altered": r.get("altered") or [], "plant_states": r.get("plant_states"), "lawn_seen": r.get("lawn_seen"), "part_changed": found.get("part_changed") or [],
            "added": r.get("added_names") or [], "path_seen": r.get("new_path_seen"), "issues": r.get("issues", ""),
            "measured": {k: v for k, v in found.items() if isinstance(v, (int, float, bool))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--repeat", type=int, default=1, help="ask the reviewer this many times, to see how steady it is")
    parser.add_argument("--website", action="store_true", help="the runs were made with --website")
    args = parser.parse_args()
    jobs = []
    for folder in args.folders:
        for result in json.loads((folder / "results.json").read_text())["results"]:
            if "error" not in result:
                jobs += [(folder, result, raw, args.website) for raw in sorted((folder / "raw").glob(f"{result['name']}-[0-9].img"))] * args.repeat
    print(f"{len(jobs)} reviews, about ${len(jobs) * 0.015:.2f}")
    out = []
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for r in pool.map(lambda job: score_one(*job), jobs):
            out.append(r)
            print(f"{r['run']} {r['drawing']}: {'passed' if r['passed'] else 'not passed'} {r['points']} points, rules broken: "
                  f"{', '.join(r['rules_broken']) or 'none'}; failed: {', '.join(r['failed']) or 'none'}; {r['issues'][:160]}")
    (args.folders[0] / "scores.json").write_text(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
