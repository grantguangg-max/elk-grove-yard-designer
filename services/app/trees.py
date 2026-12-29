"""Where a new tree has room, and plans without one (ADR-0032, v26.7).

Told to keep new trees 10 feet from the kept plants, the planner still put one before a kept bush, and wrote that it
was 10 feet away. In the photo it stood right in front of it. So the photo's outlines decide now: they give the parts
of the picture where a tree hides no kept plant and no door, and when there is no such part the plan gets no new tree.
A tree the homeowner asked for always stays.

All positions are 0-1000 from the left edge of the photo, as in area.py.
"""
import re

import area
import plants as plant_list

# A three-year-old redbud in the test pictures: its crown reached 94 to 140 to each side of the trunk.
CROWN = 140
DOOR_CLEAR = 60        # a trunk this far beside a door leaves the way in open
NARROWEST = 40         # less room than this isn't worth naming
EDGE = 50              # nor a spot at the very edge of the photo (v27.2): four plans had a redbud there, and no picture did
TALL = 400             # a kept plant this high is a tree: only its trunk and lower part can be hidden

_WANTS = re.compile(r"\b(?:add|plant|want|like|love|new|need|include)\b[^.!?]*\btrees?\b", re.IGNORECASE)
_NOT = re.compile(r"\b(?:no|not|never|without|remove|avoid)\b|n't\b", re.IGNORECASE)
# A new tree that the plan's own plant list doesn't name.
_NEW_TREE = re.compile(r"\bmulti-?trunk(?:ed)?\b|\b(?:new|young|specimen|accent|ornamental|focal)\s+"
                       r"(?:(?!(?:under|beneath|below|around|near|by|beside|behind|at|to|of|and)\b)[\w'-]+\s+){0,3}trees?\b",
                       re.IGNORECASE)
_BRACKETS = re.compile(r"\(.*?\)")


def _spread(points):
    """How far a kept plant reaches from side to side, where a new tree could hide it."""
    top, bottom = min(p[1] for p in points), max(p[1] for p in points)
    low = [p[0] for p in points if bottom - top <= TALL or p[1] >= bottom - 0.35 * (bottom - top)]
    return min(low), max(low)


def room(yard):
    """The parts of the photo where a new tree may stand, as [(from, to)]. [] when there is none.
    None when nothing is known, or no plant stays: then the general rules are enough."""
    kept = [p["points"] for p in (yard or {}).get("plants") or [] if p.get("points")]
    grounds = [a for a in (yard or {}).get("areas") or [] if a]
    walk = area.walk_across((yard or {}).get("walks"))
    if not grounds or not (kept or walk):
        return None
    taken = [(left - CROWN, right + CROWN) for left, right in map(_spread, kept)]
    for door in [*((yard or {}).get("garage") or []), *((yard or {}).get("door") or [])]:
        taken.append((min(p[0] for p in door) - DOOR_CLEAR, max(p[0] for p in door) + DOOR_CLEAR))
    if walk:            # v29.7 (ADR-0065): the only room left for a tree was right on the walk along the house, and it was drawn there
        taken.append(walk)
    free = []
    for ground in grounds:
        parts = [(max(EDGE, min(p[0] for p in ground)), min(1000 - EDGE, max(p[0] for p in ground)))]
        for a, b in taken:
            parts = [piece for x, y in parts for piece in ((x, min(y, a)), (max(x, b), y)) if piece[1] > piece[0]]
        free += parts
    # v28: past the driveway, on the side away from the front door, the lawn often belongs to the neighbor. No new tree there.
    garage, door = ([p for g in (yard or {}).get(k) or [] for p in g] for k in ("garage", "door"))
    if garage and door:
        left, right = min(p[0] for p in garage), max(p[0] for p in garage)
        middle = sum(p[0] for p in door) / len(door)
        if middle < left:
            free = [(x, min(y, right)) for x, y in free if x < right]
        elif middle > right:
            free = [(max(x, left), y) for x, y in free if y > left]
    merged = []
    for x, y in sorted(free):
        if merged and x <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(y, merged[-1][1]))
        else:
            merged.append((x, y))
    return [(round(x), round(y)) for x, y in merged if y - x >= NARROWEST]


def in_words(parts):
    """'between 0% and 12% of the way across the photo from its left edge'."""
    return " or ".join(f"between {round(x / 10)}% and {round(y / 10)}%" for x, y in parts) \
        + " of the way across the photo from its left edge"


# "planted at 96-100% across photo from left edge": our own measure, copied into the plan people read (v27.2).
_AT = (r"(?:\b(?:planted|placed|standing|positioned|where its trunk stands|with its trunk)\s+)?(?:\b(?:at|between|about|from)\s+)*"
       r"(?:\d+\s*%?\s*(?:-|–|to|and)\s*)?\d+\s*%[^,.;()]*?\bphoto\b(?:\s+from\s+(?:(?:its|the)\s+)?left(?:\s+edge)?)?")
_PERCENT = re.compile(rf"\s*\({_AT}\)|,?\s*{_AT}", re.IGNORECASE)


def without_percents(text):
    """A text for people, without places given as a share of the photo's width."""
    return re.sub(r"\s+([,.;)])", r"\1", _PERCENT.sub("", str(text or "")))


def is_tree(name):
    listed = plant_list.find(_BRACKETS.sub(" ", str(name)), cutoff=0.9)
    return bool(listed and listed["type"] == "tree") or bool(re.search(r"\btree\b", str(name), re.IGNORECASE))


def asked(prefs):
    """True when the homeowner asked for a tree: a plant they chose, the shade tree feature, or their note."""
    note = str(prefs.get("notes") or "")
    return ("shade_tree" in (prefs.get("features") or [])
            or any(c.get("type") == "tree" or is_tree(c.get("name", "")) for c in prefs.get("plants") or [])
            or any(_WANTS.search(s) and not _NOT.search(s) for s in re.split(r"(?<=[.!?;])\s+", note)))


def without_trees(ideas):
    """A style's focal point ideas ("one; or two; or three") without the trees."""
    parts = [re.sub(r"^or\s+", "", p.strip()) for p in str(ideas).split(";")]
    kept = [p for p in parts if not re.search(r"\btrees?\b|\bredbud\b|\bmyrtle\b|multi-trunk", p, re.IGNORECASE)]
    return "; or ".join(kept) or "a group of low flowering plants"


def _words(plan):
    """The names a plan uses for its new trees: 'western redbud', and 'redbud' alone."""
    names = set()
    for p in plan.get("plants") or []:
        name = str(p.get("name") or "") if isinstance(p, dict) else ""
        if name and is_tree(name):
            bare = " ".join(_BRACKETS.sub(" ", name).lower().split())
            listed = plant_list.find(bare, cutoff=0.9)
            names |= {bare} | {n.lower() for n in ([listed["name"], *listed["aka"]] if listed else []) if n.lower() in bare}
    return names


def _finder(plan):
    names = sorted(_words(plan), key=len, reverse=True)
    named = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in names) + r")s?\b", re.IGNORECASE) if names else None
    return lambda text: bool(_NEW_TREE.search(str(text)) or (named and named.search(str(text))))


def planned(plan):
    """True when the plan still has a new tree."""
    has = _finder(plan)
    texts = [plan.get(k) for k in ("picture", "focal_point", "design_summary", "visual_details")]
    texts += [z.get("design") for z in plan.get("zones") or [] if isinstance(z, dict)]
    return bool(_words(plan)) or any(has(t) for t in texts if t)


FILL = "Groups of the low plants from the other beds, in mulch."


def take_out(plan):
    """The plan without its new trees: out of the plant list, and every sentence about them out of the texts."""
    has = _finder(plan)

    def tidy(text, instead=""):
        parts = re.split(r"(?<=[.;])\s+", str(text or ""))
        kept = [p for p in parts if not has(p)]
        return str(text or "") if len(kept) == len(parts) else " ".join([*kept, instead]).strip(" ;")
    out = {**plan, "plants": [p for p in plan.get("plants") or [] if not (isinstance(p, dict) and is_tree(p.get("name") or ""))]}
    out["zones"] = [{**z, "design": tidy(z.get("design"), FILL)} if isinstance(z, dict) else z for z in plan.get("zones") or []]
    if plan.get("picture"):
        out["picture"] = tidy(plan["picture"], "Groups of the same low plants fill the rest of the beds, in mulch.")
    for key in ("focal_point", "design_summary", "visual_details", "phasing", "care"):
        if plan.get(key):
            out[key] = tidy(plan[key])
    return out


def optional(plan):
    """A plan whose new tree the finished picture doesn't show (v27.2): the tree says so and isn't on the shopping list.
    Its sentences stay as they are, because taking it out of them also lost the boulders and the first planting step."""
    has = _finder(plan)
    out = {**plan, "plants": [{**p, "optional": True, "why": "Optional. The picture doesn't show this tree, so it isn't on the shopping list."}
                              if isinstance(p, dict) and is_tree(p.get("name") or "") else p for p in plan.get("plants") or []]}
    out["zones"] = [{**z, "design": "The picture shows this area without the tree. " + str(z["design"])}
                    if isinstance(z, dict) and has(z.get("design")) else z for z in plan.get("zones") or []]
    return out
