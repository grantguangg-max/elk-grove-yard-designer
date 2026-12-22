#!/usr/bin/env python3
"""Try "mark the lawn and beds for me" on a photo, before or after deploying (ADR-0018).

Uses the Gemini key in SSM (your AWS credentials) and the model in infra/cdk.json
(segmentModel), or --model. Saves PHOTO-area.jpg next to the photo with the
suggested areas shaded green, and prints them.

Usage:
  python3 scripts/try_auto_area.py ~/Pictures/yard.jpg
  python3 scripts/try_auto_area.py ~/Pictures/yard.jpg --model gemini-3.5-flash
"""
import argparse
import io
import time
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))
os.environ.setdefault("AWS_REGION", "us-east-2")


def main():
    context = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("photo")
    parser.add_argument("--model", default=context.get("segmentModel", "gemini-3.8-flash"))
    parser.add_argument("--timeout", type=int, default=22, help="seconds (the site allows 22)")
    args = parser.parse_args()
    os.environ["SEGMENT_MODEL"] = args.model
    os.environ["GEMINI_KEY_PARAM"] = context["geminiKeyParameter"]

    from PIL import Image  # noqa: E402

    import area  # noqa: E402
    import gemini  # noqa: E402

    path = Path(args.photo).expanduser()
    photo = Image.open(path).convert("RGB")
    photo.thumbnail((1024, 1024))
    buffer = io.BytesIO()
    photo.save(buffer, "JPEG", quality=85)
    started = time.time()
    try:
        raw = gemini.segment_yard(buffer.getvalue(), timeout=args.timeout)
    except gemini.GeminiError as err:
        raise SystemExit(f"Gemini's answer couldn't be used: {err}")
    took = time.time() - started
    areas = area.clean_polygons(raw)
    print(f"Model: {args.model}, thinking: {gemini._thinking['level'] or 'default'}, took {took:.1f} s "
          f"(the site allows 22 s). {len(areas)} areas:")
    for item, answer in zip(areas, raw):
        print(f"  - {item['label']} ({len(item['points'])} points)")
        print(f"      box_2d {answer.get('box_2d')}, first points as sent {(answer.get('mask') or [])[:2]}, "
              f"read as [x, y] {item['points'][:2]}")
    mask = area.from_polygons([a["points"] for a in areas], photo.width, photo.height)
    print(f"Marked: {area.coverage(mask):.0%} of the photo")
    out = Path.home() / (path.stem + "-area.jpg")
    out.unlink(missing_ok=True)
    out.write_bytes(area.overlay(photo, mask))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
