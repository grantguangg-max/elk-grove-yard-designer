"""Where the finished picture shows each plant, for the planting map (ADR-0062).

The picture is looked at once, by the small model that outlines yards (a fraction of a cent), when a Pass holder first types their
measurements. The answer is saved with the design. It is only boxes in the picture: web/plantmap.js turns them into places in the yard,
and every distance still comes from the homeowner's tape measure. Without an answer the map goes by the plan's words, as before.
"""
import json
import os

import gemini
from common import client, log, now, table

KINDS = ("plant", "boulder", "garage_door", "front_door", "walk", "sidewalk", "curb")
MOST = 60
VERSION = 1
SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {"box_2d": {"type": "ARRAY", "items": {"type": "INTEGER"}}, "kind": {"type": "STRING", "enum": list(KINDS)},
                       "name": {"type": "STRING"}},
        "required": ["box_2d", "kind"],
    },
}


def question(names):
    return (
        "This picture shows a home's front yard after a new planting design. Find where things stand. These plants were planned: "
        + "; ".join(names) + ". "
        'Kind "plant": every plant or drift of plants in this yard that looks like one of them, with "name" exactly as in that list. One box '
        "for each plant that stands apart, and one box for a drift where plants of the same kind touch. Look everywhere: beside the walk, "
        "against the house, along the sidewalk, on both sides of the driveway, and in the strip between the sidewalk and the street. The box "
        "reaches from the top of its leaves down to the ground it stands on. Leave out plants that aren't on the list, and plants next door. "
        'Kind "boulder": each large rock. Kind "garage_door" and kind "front_door": this home\'s own, tight around the door, down to the '
        'ground. Kind "walk": the paved way from the sidewalk or the driveway to the front door. Kind "sidewalk": the public sidewalk that '
        'runs across the picture, one box. Kind "curb": the curb of the street, one box. Leave out what you can\'t see. '
        'Output a JSON list where each entry has the 2D bounding box in the key "box_2d", the kind in "kind" and, for a plant, "name".')


def clean(raw, names):
    """Only sound boxes, [top, left, bottom, right] from 0 to 1000, and only plants of this design."""
    known = {str(n).strip().lower(): n for n in names}
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("kind") not in KINDS:
            continue
        box = item.get("box_2d")
        if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in box):
            continue
        box = [max(0, min(1000, int(v))) for v in box]
        if box[2] - box[0] < 3 or box[3] - box[1] < 3:
            continue
        thing = {"kind": item["kind"], "box": box}
        if item["kind"] == "plant":
            name = known.get(str(item.get("name", "")).strip().lower())
            if not name:
                continue
            thing["name"] = name
        if thing not in out:
            out.append(thing)
    return out[:MOST]


def saved(design):
    """What the map page needs, or None. size: the picture's own, because boxes run 0 to 1000 both ways."""
    spots = design.get("map_spots") or {}
    size = design.get("image_size")
    if int(spots.get("version") or 0) != VERSION or not size:
        return None
    return {"size": [int(v) for v in size], "things": spots.get("things") or []}


def look(design, names, shrink):
    """Ask once and save. Never fails hard: the map works without it."""
    try:
        jpeg = client("s3").get_object(Bucket=os.environ["MEDIA_BUCKET"], Key=design["design_key"])["Body"].read()
        things = clean(gemini.segment_yard(shrink(jpeg), timeout=14, prompt=question(names), schema=SCHEMA), names)
    except Exception as err:  # noqa: BLE001 - the plan's words still say where things go
        log("map_spots_error", error=type(err).__name__, detail=str(err)[:200])
        return design
    spots = {"version": VERSION, "at": now(), "things": things}
    table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET map_spots = :s", ExpressionAttributeValues={":s": json.loads(json.dumps(spots))})
    log("map_spots", design=design["pk"][7:], plants=sum(t["kind"] == "plant" for t in things), things=len(things))
    return {**design, "map_spots": spots}
