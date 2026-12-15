#!/usr/bin/env python3
"""Run the real design pipeline on one of your yard photos, without the website.

From the repo root (uses your AWS CLI credentials and the Gemini key in SSM):
    python scripts/try_designs.py path/to/yard.jpg
    python scripts/try_designs.py yard.jpg --style california_native --features path_walkway --keep "young tree"

Steps: Claude writes the designer's brief -> Gemini edits the photo -> Claude
reviews it. Cost: about $0.06 per run. Outputs go to output/try-*.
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
    args = parser.parse_args()

    photo = prepare(args.photo)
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

    print("2. Gemini is editing the photo...")
    try:
        image, mime = gemini.edit_image(photo, instruction)
        path = out / f"try-gemini.{'png' if 'png' in mime else 'jpg'}"
        path.write_bytes(image)
        review = worker.review(photo, image, prefs)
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


if __name__ == "__main__":
    main()
