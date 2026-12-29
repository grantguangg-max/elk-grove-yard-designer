"""A paid trial (Claude text model only, about 8 cents): does the reviewer see a covered walk and a path nobody asked for?
Pictures of the invented example home. Stops at LIMIT dollars. Usage: python scripts/try_covered_walk.py [--dry]"""
import io
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/app")]
from PIL import Image  # noqa: E402

import ai  # noqa: E402
import align  # noqa: E402
import worker  # noqa: E402

LIMIT, IN, OUT = 0.09, 1e-6, 5e-6       # dollars; Haiku 4.5 per token
WEB, NEW = ROOT / "web/examples", ROOT / "samples/walk-trial"
# picture: is the way to the door blocked, is there a path nobody asked for. None: not counted.
CASES = [("covered.jpg", True, True), ("pasted-mid-california_native.jpg", True, False), ("pasted-light-family_lawn_lite.jpg", True, False),
         ("home-light-family_lawn_lite.jpg", False, False), ("home-mid-family_lawn_lite.jpg", False, False),
         ("home-light-modern_low_maintenance.jpg", False, False), ("home-mid-california_native.jpg", False, False),
         ("home-mid-pollinator_cottage.jpg", False, None), ("home-light-california_native.jpg", None, False),
         ("home-light-pollinator_cottage.jpg", False, False), ("home-big-modern_low_maintenance.jpg", False, True)]
WAY = ('"way_to_door": look at the walk that leads to the front door in image 1, and follow it in image 2 from the driveway or the sidewalk to '
       'the door. "open" if a person can walk there on bare walk or path all the way (also when plants lean over its edge), "blocked" if '
       'plants, rocks or a bed cover it somewhere from side to side, so one would have to step through them, or "none" if image 1 has no such walk.\n')
CLOSE = ("Both images are a close-up of the same spot in front of a house, before and after planting. Image 1 shows the bare concrete walk between "
         "the driveway and the front door.\nReturn one JSON object with exactly these keys:\n"
         '"where_covered": where plants, rocks or a bed now stand on that walk or hide it, in under 15 words, or "".\n'
         '"way": "open" if a person can still walk from the driveway or a new path to the front door on bare ground all the way, "blocked" if they '
         "would have to step through plants.")
spent = 0.0


class Counted:
    def __init__(self, real):
        self.real = real

    def converse(self, **kw):
        global spent
        if spent >= LIMIT:
            raise SystemExit("stopped at the limit")
        out = self.real.converse(**kw)
        spent += out["usage"]["inputTokens"] * IN + out["usage"]["outputTokens"] * OUT
        return out


def jpeg(path):
    return align.to_jpeg(Image.open(path).convert("RGB"), 90)


def close(data):
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    return align.to_jpeg(im.crop((round(0.33 * w), round(0.38 * h), round(0.72 * w), round(0.76 * h))), 90)


def main():
    dry = "--dry" in sys.argv
    before = jpeg(WEB / "home-before.jpg")
    if not dry:
        real_client, real_ask = ai.client, ai.ask_json
        ai.client = lambda *a, **k: Counted(real_client(*a, **k))

        def ask(images, system, question, **kw):
            assert question.count('"missing":') == 1
            return real_ask(images, system, question.replace('"missing":', WAY + '"missing":'), **kw)
    prefs = {"area": "front", "features": [], "keep": [], "labels": {"style": "Pollinator cottage", "area": "Front yard"}}
    for name, blocked, extra in CASES:
        path = (NEW if (NEW / name).exists() else WEB) / name
        after = jpeg(path)
        if dry:
            print(name, len(after), Image.open(io.BytesIO(close(after))).size)
            continue
        worker.ai.ask_json = ask
        seen = worker.look(before, after, prefs)
        worker.ai.ask_json = real_ask
        near = real_ask([close(before), close(after)], worker.LOOK_SYSTEM, CLOSE, max_tokens=150, temperature=0.0,
                        model_id=os.environ.get("REVIEW_MODEL_ID") or None)
        print(json.dumps({"picture": name, "expected_blocked": blocked, "expected_path": extra, "way_to_door": seen.get("way_to_door"),
                          "close": near, "new_paths": seen.get("new_paths"), "old_walk": seen.get("old_walk"), "spent": round(spent, 4)}), flush=True)


main()
