"""Where the finished picture shows each plant, for the planting map (ADR-0062).

The picture is looked at once, by the small model that outlines yards (under a cent), when a Pass holder first types their
measurements. The answer is saved with the design. It is only boxes in the picture: web/plantmap.js turns them into places in the yard,
and every distance still comes from the homeowner's tape measure. Without an answer the map goes by the plan's words, as before.
"""
import json
import os

import gemini
import plant_facts
from common import client, log, now, table

KINDS = ("plant", "boulder", "garage_door", "front_door", "walk", "sidewalk", "curb", "fountain", "seat_wall", "patio", "fire_pit")
MOST = 60
VERSION = 1
SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {"box_2d": {"type": "ARRAY", "items": {"type": "INTEGER"}}, "kind": {"type": "STRING", "enum": list(KINDS)},
                       "name": {"type": "STRING"}, "ends": {"type": "ARRAY", "items": {"type": "INTEGER"}}},
        "required": ["box_2d", "kind"],
    },
}


def _described(name):
    """"Little Ollie dwarf olive (a shrub about 6 ft high)": the model doesn't know every cultivar by its name."""
    look = plant_facts.drawing(name)
    if not look:
        return name
    flowers = f", {look['flower']} flowers" if look.get("flower") else ""
    return f"{name} (a {look['leaf']}-leaved {look['kind']} up to {look['height']:g} ft high{flowers})"


def question(names):
    return (
        "The first picture is a home's front yard today. The second is the same view with a new planting design. Find where things stand in the "
        "second picture. These plants were planned: " + "; ".join(_described(n) for n in names) + ". Look for each of them in turn. A shrub or tree that is "
        "in the first picture at the same place was there before: never give it a name from the list. "
        'Kind "plant": every plant or drift of plants in this yard that looks like one of them, with "name" as in that list, without the words in brackets. One box '
        "for each plant that stands apart, and one box for a drift where plants of the same kind touch. Look everywhere: beside the walk, "
        "against the house, along the sidewalk, on both sides of the driveway, and in the strip between the sidewalk and the street. The box "
        "reaches from the top of its leaves down to the ground it stands on. Leave out plants that aren't on the list, and plants next door. "
        'Kind "boulder": each large rock. Kind "garage_door" and kind "front_door": this home\'s own, tight around the door, down to the '
        'ground. Kind "walk": the paved way from the sidewalk or the driveway to the front door. Kind "sidewalk": the public sidewalk that '
        'runs across the picture, one box from the left side to the right side, also where new plants hide part of it: the first picture shows it; '
        'give "ends" too, the height of its edge on the house\'s side at the left and at the right end of the box, 0 to 1000 like the box. Kind "fountain", "seat_wall" (a low '
        'stone wall, one box each), "patio" and "fire_pit": only new ones. Kind "curb": the curb of the street, one box. Leave out what you can\'t see. '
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
            said = str(item.get("name", "")).strip().lower()
            name = known.get(said) or known.get(said.split(" (")[0])
            if not name:
                continue
            thing["name"] = name
        ends = item.get("ends")
        if item["kind"] == "sidewalk" and isinstance(ends, list) and len(ends) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and box[0] - 30 <= v <= box[2] + 30 for v in ends):
            thing["ends"] = [max(0, min(1000, int(v))) for v in ends]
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
        before, after = (shrink(client("s3").get_object(Bucket=os.environ["MEDIA_BUCKET"], Key=key)["Body"].read())
                         for key in (design.get("before_key") or design["clean_key"], design["design_key"]))
        things = clean(gemini.segment_yard(before, timeout=16, prompt=question(names), schema=SCHEMA, extra_images=[after]), names)
    except Exception as err:  # noqa: BLE001 - the plan's words still say where things go
        log("map_spots_error", error=type(err).__name__, detail=str(err)[:200])
        return design
    spots = {"version": VERSION, "at": now(), "things": things}
    table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET map_spots = :s", ExpressionAttributeValues={":s": json.loads(json.dumps(spots))})
    log("map_spots", design=design["pk"][7:], plants=sum(t["kind"] == "plant" for t in things), things=len(things))
    return {**design, "map_spots": spots}
