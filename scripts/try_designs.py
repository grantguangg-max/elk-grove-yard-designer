#!/usr/bin/env python3
"""Run the real design pipeline on one of your yard photos, without the website.

From the repo root (uses your AWS CLI credentials and the Gemini key in SSM):
    python scripts/try_designs.py path/to/yard.jpg
    python scripts/try_designs.py yard.jpg --style california_native --features path_walkway --keep "young tree"

Steps: Claude writes the designer's brief -> Gemini edits the photo -> the
result is fitted and lined up with your photo (align.py) -> Claude reviews it.
Cost: about $0.06 per run. Outputs go to output/try-*; open
output/try-compare.html in a browser to drag the before/after slider.

Home page examples: add --save-example to copy the lined-up pair into
web/examples/ for that style. Run it once per style on the same photo:
    python scripts/try_designs.py yard.jpg --style california_native --save-example
Only use a photo you are happy to show publicly (cover the house number first).
"""
import argparse
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
os.environ.update({
    "AWS_DEFAULT_REGION": CONTEXT["appRegion"],
    "TEXT_MODEL_ID": CONTEXT["textModelId"], "TEXT_MODEL_REGION": CONTEXT["textModelRegion"],
    "GEMINI_MODEL": CONTEXT["geminiModel"], "GEMINI_KEY_PARAM": CONTEXT["geminiKeyParameter"],
})
sys.path.insert(0, str(ROOT / "services" / "app"))

from PIL import Image, ImageDraw, ImageOps  # noqa: E402

import align  # noqa: E402
import estimate  # noqa: E402
import gemini  # noqa: E402
import worker  # noqa: E402
from options import validate_prefs  # noqa: E402


def prepare(path):
    """Resize like the website does (long side 1536, multiples of 64), no EXIF."""
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    scale = min(1, 1536 / max(image.size))
    size = tuple(max(320, round(v * scale / 64) * 64) for v in image.size)
    buffer = io.BytesIO()
    image.resize(size, Image.LANCZOS).save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("photo")
    parser.add_argument("--style", default="modern_low_maintenance",
                        choices=["california_native", "modern_low_maintenance", "pollinator_cottage", "family_lawn_lite"])
    parser.add_argument("--area", default="front", choices=["front", "back"])
    parser.add_argument("--sqft", type=int, default=500)
    parser.add_argument("--lawn", default="replace_part", choices=["replace_all", "replace_part", "keep", "no_lawn"])
    parser.add_argument("--change", default="balanced", choices=["refresh", "balanced", "makeover"])
    parser.add_argument("--budget", default="not_sure")
    parser.add_argument("--features", nargs="*", default=[])
    parser.add_argument("--keep", nargs="*", default=[], help='e.g. --keep "young tree"')
    parser.add_argument("--save-example", action="store_true",
                        help="also save the pair to web/examples/ for the home page slider")
    args = parser.parse_args()

    base, photo = align.prepare_base(prepare(args.photo))
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    prefs = validate_prefs({"area": args.area, "sqft": args.sqft, "style": args.style, "lawn": args.lawn,
                            "change": args.change, "budget": args.budget, "features": args.features,
                            "keep": args.keep}, args.keep)

    print("1. Claude is writing the designer's brief...")
    cost = estimate.compute(prefs)
    plan = worker.make_plan(photo, prefs, cost, "")
    for z in plan.get("zones") or []:
        print(f"   - {z.get('where')}: {z.get('design')}")
    instruction = worker.gemini_instruction(prefs, plan)
    (out / "try-brief.txt").write_text(instruction)
    print("   (full brief saved to output/try-brief.txt)")

    tiles = [("Original", Image.open(io.BytesIO(photo)))]
    (out / "try-before.jpg").write_bytes(photo)

    print("2. Gemini is editing the photo...")
    try:
        raw, mime = gemini.edit_image(photo, instruction)
        (out / f"try-gemini-raw.{'png' if 'png' in mime else 'jpg'}").write_bytes(raw)
        image, fit = align.match_to(base, raw)
        print(f"   Gemini sent {fit['gemini_size'][0]}x{fit['gemini_size'][1]}; fitted to {fit['width']}x{fit['height']}"
              f" (cropped: {fit['cropped']}); alignment: zoom {fit['scale']}, shift {fit['dx']},{fit['dy']} px")
        path = out / "try-gemini.jpg"
        path.write_bytes(image)
        write_compare(out)
        if args.save_example:
            save_example(photo, image, args.style)
        review = worker.review(photo, image, prefs, plan)
        print(f"   saved {path.relative_to(ROOT)}; review: {json.dumps(review)}")
        tiles.append(("Gemini " + ("(passed review)" if worker.passed(review) else "(review: " + str(review.get("issues", ""))[:40] + ")"),
                      Image.open(io.BytesIO(image))))
    except Exception as err:  # show the failure and keep going
        print(f"   Gemini FAILED: {err}")

    width = 640
    rows = []
    for label, image in tiles:
        image = image.convert("RGB").resize((width, round(image.height * width / image.width)))
        canvas = Image.new("RGB", (width, image.height + 36), "white")
        canvas.paste(image, (0, 36))
        ImageDraw.Draw(canvas).text((10, 10), label, fill="black")
        rows.append(canvas)
    sheet = Image.new("RGB", (width * len(rows), max(r.height for r in rows)), "white")
    for i, r in enumerate(rows):
        sheet.paste(r, (i * width, 0))
    sheet.save(out / "try-sheet.jpg", quality=85)
    print("Side-by-side: output/try-sheet.jpg")


def write_compare(out):
    """A local page with the same slider as the website, for checking alignment."""
    (out / "try-compare.html").write_text("""<!doctype html><meta charset="utf-8"><title>Before / after</title>
<link rel="stylesheet" href="../web/styles.css">
<body style="padding:24px;background:#F3F8F1"><div style="max-width:1100px;margin:auto">
<div class="compare" data-compare>
<img class="compare-before" src="try-before.jpg" alt="Before"><img class="compare-after" src="try-gemini.jpg" alt="After">
<div class="compare-line"></div><div class="compare-handle" aria-hidden="true"></div>
<span class="compare-tag compare-tag-before">Before</span><span class="compare-tag compare-tag-after">After</span>
</div></div><script src="../web/compare.js"></script></body>""")
    print("   drag the slider: output/try-compare.html")


def save_example(photo, image, style):
    folder = ROOT / "web" / "examples"
    folder.mkdir(exist_ok=True)
    manifest_path = folder / "examples.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    before_path = folder / "before.jpg"
    if before_path.exists() and before_path.read_bytes() != photo and manifest.get("after"):
        # A different photo: earlier "after" images would no longer line up.
        print("   new photo: clearing the earlier examples so every style matches this one")
        for old in manifest["after"].values():
            (ROOT / "web" / old).unlink(missing_ok=True)
        manifest["after"] = {}
    before_path.write_bytes(photo)
    (folder / f"after-{style}.jpg").write_bytes(image)
    manifest["before"] = "examples/before.jpg"
    manifest.setdefault("after", {})[style] = f"examples/after-{style}.jpg"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"   saved web/examples/after-{style}.jpg for the home page")


if __name__ == "__main__":
    main()
