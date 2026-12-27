#!/usr/bin/env python3
"""Try four seasons on a finished design, before building the feature.

Makes, from one of your designs on yardviz.com:
  1. a PREVIEW: one image with all four seasons in a 2x2 grid, from ONE Gemini
     request (what 1 credit would buy);
  2. FULL-SIZE seasons, one Gemini request each (what "see full size" would buy).

The design itself is spring. Only the yard the design changed may change; your
house is pasted back from the design in every season, as the site does.

Unless you pass --no-notes, it first asks the site's text model (Haiku) how each
plant in the design looks here in each season, and adds those notes to the
instructions. The real feature would take them from our checked plant list; run
once with and once without to see the difference.

Read-only on the site: nothing is saved to AWS. Costs a few cents in Gemini
requests (2 by default). Images are saved to your Windows Downloads folder.

Usage:
  python3 scripts/try_seasons.py DESIGN_ID
  python3 scripts/try_seasons.py DESIGN_ID --full all
  python3 scripts/try_seasons.py DESIGN_ID --full none --no-notes
"""
import argparse
import concurrent.futures
import io
import json
import os
import sys
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))
os.environ.setdefault("AWS_REGION", "us-east-2")
os.environ.setdefault("TEXT_MODEL_REGION", "us-east-2")
os.environ.setdefault("TEXT_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")

SEASONS = ("summer", "fall", "winter")
LABELS = {"spring": "Spring", "summer": "Late summer", "fall": "Fall", "winter": "Winter"}
WHEN = {"summer": "LATE SUMMER (late August, hot and dry)", "fall": "FALL (mid-November)",
        "winter": "WINTER (late January, after the winter rains)"}

RULES = (
    "Keep everything else identical: the camera position and framing, the house and its windows, doors, roof "
    "and colors, the garage, driveway, paving, walls, fences, boulders and furniture, the sky, the time of day "
    "and the sunlight. Do not add, remove or move any plant or object; every plant stays the same size and in "
    "the same place. Only the plants' leaves, flowers and colors change for the season. This is Sacramento, "
    "California: no snow, no frost, no rain, no puddles. Photorealistic, the same photographic look as the input."
)


def stack_outputs():
    stack = boto3.client("cloudformation", region_name="us-east-2").describe_stacks(StackName="YardSiteStack")
    return {o["OutputKey"]: o["OutputValue"] for o in stack["Stacks"][0]["Outputs"]}


def out_dir():
    downloads = Path("/mnt/c/Users/casse/Downloads")
    return downloads if downloads.is_dir() else Path.home()


# ---------- what may change ----------

def changed_area(before, concept, threshold=28, max_share=0.7):
    """Where the design differs from the photo, for designs with no marked area."""
    from PIL import Image, ImageChops, ImageFilter
    if before.size != concept.size:
        before = before.resize(concept.size, Image.LANCZOS)
    small = (max(64, concept.width // 4), max(64, concept.height // 4))
    a = before.convert("L").resize(small).filter(ImageFilter.GaussianBlur(2))
    b = concept.convert("L").resize(small).filter(ImageFilter.GaussianBlur(2))
    diff = ImageChops.difference(a, b).point(lambda v: 255 if v >= threshold else 0)
    diff = diff.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(9))
    share = sum(diff.histogram()[128:]) / (small[0] * small[1])
    if share == 0 or share > max_share:
        return None
    return diff.resize(concept.size, Image.BILINEAR)


def season_area(s3, bucket, design, before, concept):
    """Marked area plus kept plants (a kept redbud should still be bare in winter)."""
    from PIL import Image, ImageChops
    import area

    def load(key):
        if not key:
            return None
        raw = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        return area.fit(Image.open(io.BytesIO(raw)).convert("L"), concept.size)

    marked, kept = load(design.get("mask_key")), load(design.get("keep_mask_key"))
    if marked is not None:
        return (ImageChops.lighter(marked, kept) if kept is not None else marked), "marked area + kept plants"
    found = changed_area(before, concept)
    if found is not None:
        return found, "the part the design changed (no marked area)"
    return None, "whole picture (couldn't tell what changed; the house is NOT protected)"


# ---------- plant notes ----------

def plant_notes(names, design):
    import ai
    system = ("You are a horticulturist in Sacramento, California (Central Valley, USDA zone 9b, hot dry summers, "
              "mild wet winters, no snow). Answer with JSON only.")
    question = (
        "For each plant below, say briefly how it LOOKS in a Sacramento garden in each season, as a photographer "
        "would see it: leaves (green, gray, tan, colored, bare), flowers and their color, seed heads, size change. "
        'Answer {"plants": [{"name": exactly as given, "evergreen": true or false, '
        '"summer": "late August look, max 15 words", "fall": "mid-November look, max 15 words", '
        '"winter": "late January look, max 15 words"}]}.\n\nPlants: ' + json.dumps(names)
    )
    return (ai.ask_json([], system, question, max_tokens=1500, temperature=0.2).get("plants") or [])


def notes_text(notes, season):
    lines = [f"- {n['name']}: {n.get(season, '')}" for n in notes if n.get("name") and n.get(season)]
    return ("\n\nHow each plant in this garden looks then:\n" + "\n".join(lines)) if lines else ""


def generic_text(names):
    return ("\n\nThe plants in this garden include: " + ", ".join(names) +
            ". Show each one as it really looks in that season.") if names else ""


def full_instruction(season, extra):
    return ("This is a photo of a finished front or back yard garden. Show this SAME garden in "
            f"{WHEN[season]}. {RULES}{extra(season)}")


def grid_instruction(extra):
    parts = "".join(f"\n\n{LABELS[s].upper()} panel:{extra(s) or ' as it really looks then.'}" for s in SEASONS)
    return (
        "This image is a 2x2 grid showing the SAME garden four times, separated by white lines. Keep the grid, the "
        "white lines and the four panels exactly where they are. Leave the TOP-LEFT panel exactly as it is: that "
        "is spring. Change the TOP-RIGHT panel to " + WHEN["summer"] + ", the BOTTOM-LEFT panel to " + WHEN["fall"]
        + " and the BOTTOM-RIGHT panel to " + WHEN["winter"] + ". In every panel: " + RULES + parts
    )


# ---------- images ----------

def jpeg(image, quality=88):
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def label(image, text):
    from PIL import ImageDraw, ImageFont
    draw = ImageDraw.Draw(image)
    size = max(14, image.width // 22)
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:
        font = ImageFont.load_default()
    pad = size // 2
    box = draw.textbbox((0, 0), text, font=font)
    draw.rounded_rectangle((pad, pad, pad + box[2] + 2 * pad, pad + box[3] + pad * 2), radius=pad,
                           fill=(255, 255, 255))
    draw.text((pad * 2, pad + pad // 2), text, fill=(21, 35, 27), font=font)
    return image


def protect(concept, season_jpeg, mask):
    import area
    from PIL import Image
    if mask is None:
        return Image.open(io.BytesIO(season_jpeg)).convert("RGB")
    return Image.open(io.BytesIO(area.composite(concept, season_jpeg, mask, grow_up=0.03))).convert("RGB")


def grid_layout(width, height):
    """Panel size and the top-left corner of each panel, with white gutters."""
    gap = max(6, width // 120)
    pw, ph = (width - gap) // 2, (height - gap) // 2
    spots = {"spring": (0, 0), "summer": (pw + gap, 0), "fall": (0, ph + gap), "winter": (pw + gap, ph + gap)}
    return pw, ph, gap, spots


def make_grid(panels, width, height):
    from PIL import Image
    pw, ph, _gap, spots = grid_layout(width, height)
    grid = Image.new("RGB", (width, height), (255, 255, 255))
    for season, image in panels.items():
        grid.paste(image.resize((pw, ph)), spots[season])
    return grid


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("design_id")
    parser.add_argument("--full", default="winter", choices=["none", "all", *SEASONS],
                        help="full-size seasons to make, 1 Gemini request each (default: winter)")
    parser.add_argument("--no-notes", action="store_true", help="skip the per-plant season notes")
    args = parser.parse_args()

    context = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
    os.environ["GEMINI_MODEL"] = context["geminiModel"]
    os.environ["GEMINI_KEY_PARAM"] = context["geminiKeyParameter"]
    outputs = stack_outputs()
    from PIL import Image  # noqa: E402

    import align  # noqa: E402
    import gemini  # noqa: E402

    design = boto3.resource("dynamodb", region_name="us-east-2").Table(outputs["TableName"]).get_item(
        Key={"pk": f"DESIGN#{args.design_id}"}).get("Item")
    if not design or design.get("status") != "done":
        raise SystemExit("No finished design with that id.")
    s3 = boto3.client("s3", region_name="us-east-2")
    bucket = outputs["MediaBucketName"]
    before = Image.open(io.BytesIO(s3.get_object(Bucket=bucket, Key=design["before_key"])["Body"].read())).convert("RGB")
    concept_jpeg = s3.get_object(Bucket=bucket, Key=design["design_key"])["Body"].read()
    concept = Image.open(io.BytesIO(concept_jpeg)).convert("RGB")
    mask, mask_note = season_area(s3, bucket, design, before, concept)
    print(f"Design {args.design_id}: {concept.width}x{concept.height}, Gemini model {context['geminiModel']}")
    print(f"Allowed to change: {mask_note}")

    names = [str(p.get("name"))[:60] for p in (design.get("analysis") or {}).get("plants") or [] if p.get("name")][:10]
    print("Plants:", ", ".join(names) or "(none listed)")
    if names and not args.no_notes:
        notes = plant_notes(names, design)
        print("\nSeason notes from Haiku (the real feature would use our checked list):")
        for n in notes:
            print(f"  {n.get('name')} ({'evergreen' if n.get('evergreen') else 'deciduous/dormant'})")
            for s in SEASONS:
                print(f"     {LABELS[s]}: {n.get(s)}")
        extra = lambda s: notes_text(notes, s)  # noqa: E731
        tag = "notes"
    else:
        extra = lambda s: generic_text(names)  # noqa: E731
        tag = "generic"

    folder = out_dir()
    saved, requests = [], 0
    stem = f"seasons-{args.design_id[:8]}-{tag}"

    def preview():
        width, height = concept.size
        pw, ph, _gap, spots = grid_layout(width, height)
        grid_in = make_grid({s: concept for s in ("spring", *SEASONS)}, width, height)
        started = time.time()
        raw, _mime = gemini.edit_image(jpeg(grid_in), grid_instruction(extra), timeout=120)
        fitted, info = align.match_to(grid_in, raw)
        out = Image.open(io.BytesIO(fitted)).convert("RGB")
        small = concept.resize((pw, ph), Image.LANCZOS)
        small_mask = mask.resize((pw, ph)) if mask is not None else None
        panels = {"spring": label(small.copy(), LABELS["spring"])}
        for s in SEASONS:
            x, y = spots[s]
            piece = jpeg(out.crop((x, y, x + pw, y + ph)))
            panels[s] = label(protect(small, piece, small_mask), LABELS[s])
        result = make_grid(panels, width, height)
        return "preview", result, time.time() - started, info

    def full(season):
        started = time.time()
        raw, _mime = gemini.edit_image(concept_jpeg, full_instruction(season, extra), timeout=120)
        fitted, info = align.match_to(concept, raw)
        return season, label(protect(concept, fitted, mask), LABELS[season]), time.time() - started, info

    jobs = [preview] + [lambda s=s: full(s) for s in (SEASONS if args.full == "all" else
                                                       () if args.full == "none" else (args.full,))]
    print(f"\nMaking {len(jobs)} image(s), {len(jobs)} Gemini request(s)...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(job) for job in jobs]
        results = {}
        for future in futures:
            try:
                name, image, took, info = future.result()
            except (gemini.GeminiError, gemini.GeminiBlocked, gemini.GeminiTransient) as err:
                print(f"  A request failed: {type(err).__name__}: {err}")
                continue
            requests += 1
            results[name] = image
            path = folder / f"{stem}-{name}.jpg"
            image.save(path, "JPEG", quality=90)
            saved.append(path)
            print(f"  {name}: {took:.0f} s, Gemini returned {info['gemini_size'][0]}x{info['gemini_size'][1]}"
                  f"{', cropped to fit' if info['cropped'] else ''} -> {path.name}")

    if args.full == "all" and all(s in results for s in SEASONS):
        board = make_grid({"spring": label(concept.copy(), LABELS["spring"]), **{s: results[s] for s in SEASONS}}, *concept.size)
        path = folder / f"{stem}-full-grid.jpg"
        board.save(path, "JPEG", quality=90)
        print(f"  all four full-size seasons side by side -> {path.name}")
    print(f"\n{requests} Gemini request(s) succeeded. Saved in {folder}")


if __name__ == "__main__":
    main()
