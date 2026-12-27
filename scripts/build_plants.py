#!/usr/bin/env python3
"""Write web/plants.json from services/app/plants.psv (ADR-0019).

Run after editing the plant list; a test fails if the two are out of step.
  python3 scripts/build_plants.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))

import plants  # noqa: E402

OUT = ROOT / "web" / "plants.json"


def build():
    items = [plants.public(p) for p in plants.catalog()]
    return json.dumps({"version": 1, "max": plants.MAX_CHOSEN, "plants": items},
                      ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"


if __name__ == "__main__":
    text = build()
    OUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(json.loads(text)['plants'])} plants, {len(text.encode()) // 1024} KB")
