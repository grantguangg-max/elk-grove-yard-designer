#!/usr/bin/env python3
"""Use your own before/after images as the home page examples.

For designs you made by hand (for example in the Gemini app). Each "after" is
fitted and lined up with the photo (services/app/align.py), any --cover boxes
are blurred identically in every image, and the results go to web/examples/
with examples.json. Then deploy (cdk deploy) to publish them.

    python scripts/import_examples.py yard.jpg \
        --after california_native=native.jpg --after modern_low_maintenance=modern.jpg \
        --after pollinator_cottage=pollinator.jpg --after family_lawn_lite=family.jpg \
        --cover 0.578,0.456,0.02,0.032 --focus "62% 60%" --start 60 \
        --clean yard-cleaned.jpg --enhance fresh --rotate 1

--cover x,y,w,h  a box to blur (house number, plate...), as fractions of the
                 image width and height, measured from the top-left. Repeatable.
--focus          which part stays in view on phones, where the slider is cropped
                 taller ("50% 50%" is the middle).
--start          where the line starts (percent from the left); put it across the garden.
--caption        the text under the slider (optional).
--clean FILE     your photo with the paving cleaned (made once); the clean paving
                 is copied into every design, so all five images match.
--enhance        one color grade for all five: natural, fresh or warm.
--rotate DEG     straighten all five by the same angle (positive = counter-clockwise),
                 cropping off the empty corners.
Only use a photo you're allowed to publish, with the address hidden.
"""
import argparse
import io
import math
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageStat  # noqa: E402

import align  # noqa: E402

STYLES = ["california_native", "modern_low_maintenance", "pollinator_cottage", "family_lawn_lite"]


def cover(image, boxes):
    """Blur each box with soft edges. Same boxes in every image, so the slider
    shows no jump there."""
    if not boxes:
        return image
    w, h = image.size
    mask = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(mask)
    for x, y, bw, bh in boxes:
        draw.rectangle((x * w, y * h, (x + bw) * w, (y + bh) * h), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(3))
    blurred = image.filter(ImageFilter.GaussianBlur(max(6, w // 150)))
    return Image.composite(blurred, image, mask)


# How much of the photo's color cast to remove (balanced on the middle of the
# picture, usually the house), and how much color and contrast to add.
GRADES = {
    "none": None,
    "natural": {"balance": 0.0, "warm": 1.02, "color": 1.2, "contrast": 1.08, "lift": 0.92},
    "fresh": {"balance": 0.3, "warm": 1.02, "color": 1.22, "contrast": 1.09, "lift": 0.9},
    "warm": {"balance": 0.7, "warm": 1.05, "color": 1.25, "contrast": 1.1, "lift": 0.88},
}


def grade_gains(before, grade):
    """Channel gains, worked out once from the before photo and used on every image,
    so all five get exactly the same grade."""
    w, h = before.size
    r, g, b = ImageStat.Stat(before.crop((w // 4, h // 4, w * 3 // 4, h * 3 // 5))).median
    gray = (r + g + b) / 3
    gains = [1 + grade["balance"] * (gray / max(c, 1) - 1) for c in (r, g, b)]
    return [gains[0] * grade["warm"], gains[1], gains[2] / grade["warm"]]


def apply_grade(image, grade, gains):
    if not grade:
        return image
    channels = [c.point(lambda v, f=f: min(255, int(v * f))) for c, f in zip(image.split(), gains)]
    image = Image.merge("RGB", channels)
    image = image.point([min(255, int(255 * ((i / 255) ** grade["lift"]))) for i in range(256)] * 3)
    image = ImageEnhance.Contrast(image).enhance(grade["contrast"])
    image = ImageEnhance.Color(image).enhance(grade["color"])
    return image.filter(ImageFilter.UnsharpMask(radius=1.6, percent=55, threshold=2))


def carry_cleanup(original, cleaned, after, threshold=24):
    """Where the design left the photo alone (house, paving, street), use the
    cleaned photo's pixels; where the design changed things (the planting),
    keep the design. All five images then share the same clean paving."""
    diff = ImageChops.difference(original, after).convert("L").filter(ImageFilter.GaussianBlur(2))
    changed = diff.point(lambda v: 255 if v > threshold else 0)
    changed = changed.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(4))
    return Image.composite(after, cleaned, changed)


def straighten(image, degrees):
    """Rotate (counter-clockwise for positive degrees, like most photo editors'
    "-" setting... check the preview) and crop to the largest same-shape frame
    with no empty corners. Same angle for every image, so they still line up."""
    if not degrees:
        return image
    w, h = image.size
    rad = math.radians(abs(degrees))
    scale = 1 / (math.cos(rad) + max(w / h, h / w) * math.sin(rad))
    rotated = image.rotate(degrees, resample=Image.BICUBIC)
    cw, ch = round(w * scale), round(h * scale)
    left, top = (w - cw) // 2, (h - ch) // 2
    return rotated.crop((left, top, left + cw, top + ch))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("before", help="the original photo")
    parser.add_argument("--after", action="append", required=True, metavar="STYLE=FILE")
    parser.add_argument("--cover", action="append", default=[], metavar="x,y,w,h")
    parser.add_argument("--focus", default="50% 60%")
    parser.add_argument("--start", type=int, default=50, help="where the line starts, 0-100 (percent from the left)")
    parser.add_argument("--caption", default="", help="text under the slider (optional)")
    parser.add_argument("--max-side", type=int, default=1600)
    parser.add_argument("--clean", metavar="FILE",
                        help="the same photo with the paving cleaned up (made once, e.g. in Gemini); "
                             "its clean paving is carried into every design")
    parser.add_argument("--rotate", type=float, default=0.0,
                        help="straighten every image by this many degrees (positive = counter-clockwise)")
    parser.add_argument("--enhance", choices=sorted(GRADES), default="none",
                        help="one color grade applied identically to all images")
    args = parser.parse_args()

    afters = {}
    for item in args.after:
        style, _, path = item.partition("=")
        if style not in STYLES or not path:
            parser.error(f"--after needs STYLE=FILE with STYLE one of {', '.join(STYLES)}")
        afters[style] = Path(path).read_bytes()
    boxes = [tuple(float(n) for n in c.split(",")) for c in args.cover]
    if any(len(b) != 4 for b in boxes):
        parser.error("--cover needs four numbers: x,y,w,h")

    # The "before" is never bigger than the smallest "after", so neither is upscaled.
    smallest = min(max(Image.open(io.BytesIO(data)).size) for data in afters.values())
    base, _ = align.prepare_base(Path(args.before).read_bytes(), max_side=min(args.max_side, smallest))
    folder = ROOT / "web" / "examples"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("after-*.jpg"):
        old.unlink()
    cleaned = base
    if args.clean:
        cleaned_jpeg, info = align.match_to(base, Path(args.clean).read_bytes())
        cleaned = Image.open(io.BytesIO(cleaned_jpeg)).convert("RGB")
        print(f"cleaned photo lined up: zoom {info['scale']}, shift {info['dx']},{info['dy']} px")
    grade = GRADES[args.enhance]
    gains = grade_gains(cleaned, grade) if grade else None

    def finish(image):
        return straighten(cover(apply_grade(image, grade, gains), boxes), args.rotate)

    finish(cleaned).save(folder / "before.jpg", "JPEG", quality=88, progressive=True)
    manifest = {"before": "examples/before.jpg", "after": {}, "focus": args.focus, "start": args.start}
    if args.caption:
        manifest["caption"] = args.caption
    for style, data in afters.items():
        jpeg, info = align.match_to(base, data)
        image = Image.open(io.BytesIO(jpeg)).convert("RGB")
        if args.clean:
            image = carry_cleanup(base, cleaned, image)
        image = finish(image)
        image.save(folder / f"after-{style}.jpg", "JPEG", quality=88, progressive=True)
        manifest["after"][style] = f"examples/after-{style}.jpg"
        print(f"{style}: {info['gemini_size'][0]}x{info['gemini_size'][1]} -> {info['width']}x{info['height']}, "
              f"zoom {info['scale']}, shift {info['dx']},{info['dy']} px")
    (folder / "examples.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Saved {len(afters)} examples to web/examples/. Deploy to publish them.")


if __name__ == "__main__":
    main()
