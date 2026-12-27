#!/usr/bin/env python3
"""Run ready-made prompts on one photo, straight through a Gemini image model.

No planning, no mixing with the photo, no review: the picture is saved as the model drew it. Nothing
here touches the website or its settings. It uses your AWS CLI credentials and the Gemini key in SSM.

From the repo root:
    python3 scripts/try_prompts.py photo.png scripts/prompts/small-bungalow.json

Pictures are saved beside the photo. One that is already there is skipped, so a rerun only pays for
what is missing (--again makes them all again).
"""
import argparse
import io
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
os.environ.update({"AWS_DEFAULT_REGION": CONTEXT["appRegion"], "GEMINI_KEY_PARAM": CONTEXT["geminiKeyParameter"]})
sys.path.insert(0, str(ROOT / "services" / "app"))

from PIL import Image  # noqa: E402

import align  # noqa: E402
import gemini  # noqa: E402

PRICES = {"gemini-nano-banana-3": 0.034, "gemini-3.1-flash-image": 0.067}      # one 1K picture, December 2026


def draw(model, photo, prompt):
    """The picture's bytes. An empty or busy answer is asked for once more."""
    body = {"contents": [{"role": "user", "parts": [gemini._jpeg_part(photo), {"text": prompt}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]}}
    api, tries = gemini.API, 0
    while True:
        try:
            return gemini.extract_image(gemini._post(model, body, 150, api=api))[0]
        except gemini.GeminiError as err:
            if "HTTP 404" in str(err) and api != gemini.API_BETA:
                api = gemini.API_BETA                       # new models can be on the beta address first
                continue
            if not isinstance(err, gemini.GeminiNoImage) or tries:
                raise
        except gemini.GeminiTransient:
            if tries:
                raise
            time.sleep(15)
        tries += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("photo", type=Path)
    parser.add_argument("prompts", type=Path, help='a .json file: {"name": ..., "prompts": {style: text}}')
    parser.add_argument("--model", default="gemini-nano-banana-3")
    parser.add_argument("--out", type=Path, help="where to save; beside the photo if left out")
    parser.add_argument("--again", action="store_true", help="make pictures that are already there again")
    args = parser.parse_args()
    if not args.photo.is_file():
        parser.error(f"no photo at {args.photo}")
    job = json.loads(args.prompts.read_text())
    out = args.out or args.photo.parent
    out.mkdir(parents=True, exist_ok=True)
    todo = [(s, t, out / f"{job['name']} {s}.jpeg") for s, t in job["prompts"].items()]
    todo = [x for x in todo if args.again or not x[2].exists()]
    price = PRICES.get(args.model)
    print(f"{len(todo)} pictures with {args.model}" + (f", about ${len(todo) * price:.2f}" if price else ""))
    _, photo = align.prepare_base(args.photo.read_bytes())
    made = 0
    for style, prompt, place in todo:
        started = time.time()
        try:
            picture = Image.open(io.BytesIO(draw(args.model, photo, prompt))).convert("RGB")
        except Exception as err:  # noqa: BLE001 - one refusal shouldn't stop the others
            print(f"  {style}: ERROR {type(err).__name__}: {str(err)[:300]}")
            continue
        picture.save(place, "JPEG", quality=93)
        made += 1
        print(f"  {style}: saved {picture.width}x{picture.height} ({time.time() - started:.0f} s)")
    print(f"{made} of {len(todo)} made. They are in {out}")


if __name__ == "__main__":
    main()
