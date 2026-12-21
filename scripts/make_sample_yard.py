#!/usr/bin/env python3
"""Make samples/sample-yard.jpg and .json from a photo (see samples/README.md).

Runs the same cleaning and photo check as an upload, with your AWS credentials.
Usage: python3 scripts/make_sample_yard.py PHOTO.jpg
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))
os.environ.setdefault("TEXT_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
os.environ.setdefault("TEXT_MODEL_REGION", "us-east-2")
os.environ.setdefault("AWS_REGION", "us-east-2")

import photo_check  # noqa: E402


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 scripts/make_sample_yard.py PHOTO.jpg")
    raw = Path(sys.argv[1]).expanduser().read_bytes()
    photo, width, height = photo_check.clean(raw)
    result = photo_check.decide(photo_check.ask_model(photo))
    if result["verdict"] == "reject":
        raise SystemExit("The photo check rejected this photo: " + result.get("message", ""))
    if result.get("privacy"):
        raise SystemExit("The check sees " + ", ".join(result["privacy"]) + ". Cover them first (the design page's "
                         "cover tool, or any photo editor), then run this again.")
    result["size"] = f"{width}x{height}"
    (ROOT / "samples" / "sample-yard.jpg").write_bytes(photo)
    (ROOT / "samples" / "sample-yard.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["prefill"], indent=2))
    print("Wrote samples/sample-yard.jpg and samples/sample-yard.json. Deploy to publish.")


if __name__ == "__main__":
    main()
