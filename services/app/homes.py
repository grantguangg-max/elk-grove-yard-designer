"""My home: the areas of one home, their views, and the picked design for each
(ADR-0020, views ADR-0021).

One HOME#<id> record per account, made with the first design:
  {owner, name: "My home", next_later?: true, created_at,
   areas: {<area id>: {kind, label, created_at, connects?,
                       versions, pick?, look?, view_label?,        <- the first view ("v1")
                       views?: {<view id>: {label, versions, pick?, look?, created_at}}}}}

Area ids are the kind ("front", "back", "left", "right", "strip"), or
"other-<slug>" for an area the homeowner names. A wide area can have up to four
views (photos from different spots, designed as one garden). The first view
keeps the area-level fields it had before views existed, so homes made in v20
need no migration; views added later live under `views`. Every design keeps
home_id, area_id and view_id. The first finished design of a view becomes its
pick; the homeowner can star another. Landscaper accounts with many homes can
come later: the home is already its own record.

Areas connect by kind: side yards meet the front and the back; the parkway
strip meets the front; a named area connects to the front, the back or neither,
as the homeowner chooses. Matching uses those connections, and every view of an
area matches the area's other views.
"""
import re
import uuid

from botocore.exceptions import ClientError

from common import log, now, table
from options import AREAS

CONNECTS = {"front": ["left", "right", "strip"], "back": ["left", "right"], "left": ["front", "back"],
            "right": ["front", "back"], "strip": ["front"]}
NEXT_ORDER = ["front", "back", "left", "right"]
MAX_AREAS = 12
MAX_VIEWS = 4
FIRST = "v1"
VIEW_RE = re.compile(r"^v[1-9]$")
CONNECT_CHOICES = {"front": ["front"], "back": ["back"], "none": []}
LOOK_MATCH = 12  # at most this many of 64 bits differ: probably the same spot (ADR-0021)


def area_id(prefs):
    kind = prefs["area"]
    if kind != "other":
        return kind
    slug = re.sub(r"[^a-z0-9]+", "-", str(prefs.get("area_label", "")).lower()).strip("-")[:30]
    return "other-" + (slug or "area")


def kind_of(aid):
    return "other" if aid.startswith("other-") else aid


def connects_to(aid, home=None):
    """The areas this one meets. Named areas say for themselves (front, back or
    neither); the front and back also meet the named areas that chose them."""
    areas = (home or {}).get("areas", {})
    if kind_of(aid) == "other":
        return [c for c in (areas.get(aid, {}).get("connects") or []) if c in ("front", "back")]
    named = sorted((o for o, a in areas.items() if kind_of(o) == "other" and aid in (a.get("connects") or [])),
                   key=lambda o: int(areas[o].get("created_at", 0)))
    return list(CONNECTS.get(kind_of(aid), [])) + named


def views_of(area):
    """An area's views in order, each {id, label, versions, pick, look, created_at}."""
    area = area or {}
    first = {"id": FIRST, "label": area.get("view_label", ""), "versions": int(area.get("versions", 0)),
             "pick": area.get("pick"), "look": area.get("look"), "created_at": int(area.get("created_at", 0))}
    rest = [{"id": vid, "label": v.get("label", ""), "versions": int(v.get("versions", 0)), "pick": v.get("pick"),
             "look": v.get("look"), "created_at": int(v.get("created_at", 0))}
            for vid, v in (area.get("views") or {}).items()]
    return [first] + sorted(rest, key=lambda v: (v["created_at"], v["id"]))


def view_of(area, vid):
    return next((v for v in views_of(area) if v["id"] == vid), None)


def main_view(area):
    """The view that stands for the area (thumbnails, matching another area): the first with a pick."""
    return next((v for v in views_of(area) if v["pick"]), None)


def new_view_id(area):
    have = {v["id"] for v in views_of(area)}
    return next(f"v{n}" for n in range(2, 10) if f"v{n}" not in have)


def _view_path(vid):
    """Where a view's fields live, and the names the update expression needs."""
    return ("areas.#a", {}) if vid == FIRST else ("areas.#a.#w.#v", {"#w": "views", "#v": vid})


def label_for(prefs):
    return prefs.get("area_label") or AREAS.get(prefs["area"], "Area")


def ensure(user):
    """The account's home id, made on first use (two requests at once end up with one)."""
    if user.get("home_id"):
        return user["home_id"]
    home_id = uuid.uuid4().hex
    table().put_item(Item={"pk": f"HOME#{home_id}", "owner": user["pk"], "name": "My home", "areas": {},
                           "created_at": now()})
    saved = table().update_item(
        Key={"pk": user["pk"]}, UpdateExpression="SET home_id = if_not_exists(home_id, :h)",
        ExpressionAttributeValues={":h": home_id}, ReturnValues="ALL_NEW",
    )["Attributes"]["home_id"]
    if saved != home_id:  # another request made one first: use that, drop ours
        table().delete_item(Key={"pk": f"HOME#{home_id}"})
    user["home_id"] = saved
    return saved


def get(home_id):
    return table().get_item(Key={"pk": f"HOME#{home_id}"}).get("Item") if home_id else None


def add_version(home_id, aid, label, vid=FIRST, view_label=""):
    """Count a new design for this view, making the area and the view if they're new.
    Two new views at once can get the same id; they then share one view (first name wins)."""
    key = {"pk": f"HOME#{home_id}"}
    blank = {"kind": kind_of(aid), "label": str(label)[:40], "versions": 0, "created_at": now()}
    table().update_item(Key=key, UpdateExpression="SET areas.#a = if_not_exists(areas.#a, :b)",
                        ExpressionAttributeNames={"#a": aid}, ExpressionAttributeValues={":b": blank})
    if vid != FIRST:
        # "views" is a reserved word in DynamoDB expressions, hence #w.
        table().update_item(Key=key, UpdateExpression="SET areas.#a.#w = if_not_exists(areas.#a.#w, :e)",
                            ExpressionAttributeNames={"#a": aid, "#w": "views"}, ExpressionAttributeValues={":e": {}})
        view = {"label": str(view_label)[:40], "versions": 0, "created_at": now()}
        table().update_item(Key=key, UpdateExpression="SET areas.#a.#w.#v = if_not_exists(areas.#a.#w.#v, :b)",
                            ExpressionAttributeNames={"#a": aid, "#w": "views", "#v": vid},
                            ExpressionAttributeValues={":b": view})
    path, names = _view_path(vid)
    table().update_item(Key=key, UpdateExpression=f"ADD {path}.versions :one",
                        ExpressionAttributeNames={"#a": aid, **names}, ExpressionAttributeValues={":one": 1})


def name_first_view(home_id, aid, label):
    """The first view gets a name when a second one is added ("Left of the driveway")."""
    table().update_item(Key={"pk": f"HOME#{home_id}"},
                        UpdateExpression="SET areas.#a.view_label = :l",
                        ConditionExpression="attribute_exists(areas.#a)",
                        ExpressionAttributeNames={"#a": aid}, ExpressionAttributeValues={":l": str(label)[:40]})


def rename_view(home_id, aid, vid, label):
    """The first view's name lives at area level (view_label); added views keep their own label."""
    path, names = _view_path(vid)
    field = "view_label" if vid == FIRST else "label"
    table().update_item(Key={"pk": f"HOME#{home_id}"}, UpdateExpression=f"SET {path}.{field} = :l",
                        ConditionExpression=f"attribute_exists({path})",
                        ExpressionAttributeNames={"#a": aid, **names}, ExpressionAttributeValues={":l": str(label)[:40]})


def forget(home_id, aid, vid, design_id, replacement=None):
    """A design was deleted (v21.2): one version fewer, and if it was the view's pick,
    the replacement (the newest other finished version of that view) takes over. A view
    added later that has no versions left goes; so does an area with none left at all."""
    home = get(home_id)
    area = ((home or {}).get("areas") or {}).get(aid)
    view = view_of(area, vid) if area else None
    if not view:
        return
    key = {"pk": f"HOME#{home_id}"}
    path, names = _view_path(vid)
    table().update_item(Key=key, UpdateExpression=f"ADD {path}.versions :minus",
                        ConditionExpression=f"attribute_exists({path})",
                        ExpressionAttributeNames={"#a": aid, **names}, ExpressionAttributeValues={":minus": -1})
    if view["pick"] == design_id:
        if replacement:
            set_pick(home_id, aid, replacement["pk"][7:], vid, replacement.get("look"))
        else:
            table().update_item(Key=key, UpdateExpression=f"REMOVE {path}.pick, {path}.look",
                                ExpressionAttributeNames={"#a": aid, **names})
    left = {v["id"]: v["versions"] - (1 if v["id"] == vid else 0) for v in views_of(area)}
    if vid != FIRST and left[vid] <= 0:
        table().update_item(Key=key, UpdateExpression="REMOVE areas.#a.#w.#v",
                            ExpressionAttributeNames={"#a": aid, **names})
    elif all(n <= 0 for n in left.values()):
        table().update_item(Key=key, UpdateExpression="REMOVE areas.#a", ExpressionAttributeNames={"#a": aid})


def set_connects(home_id, aid, connects):
    table().update_item(Key={"pk": f"HOME#{home_id}"}, UpdateExpression="SET areas.#a.connects = :c",
                        ConditionExpression="attribute_exists(areas.#a)",
                        ExpressionAttributeNames={"#a": aid}, ExpressionAttributeValues={":c": list(connects)})


def _pick_update(vid, look):
    path, names = _view_path(vid)
    expression = f"SET {path}.pick = :d, next_later = :f" + (f", {path}.look = :l" if look else "")
    return path, names, expression + ("" if look else f" REMOVE {path}.look")


def auto_pick(home_id, aid, design_id, vid=FIRST, look=None):
    """The first finished design of a view becomes its pick. True if it did."""
    path, names, expression = _pick_update(vid, look)
    try:
        table().update_item(
            Key={"pk": f"HOME#{home_id}"}, UpdateExpression=expression,
            ConditionExpression=f"attribute_exists({path}) AND attribute_not_exists({path}.pick)",
            ExpressionAttributeNames={"#a": aid, **names},
            ExpressionAttributeValues={":d": design_id, ":f": False, **({":l": look} if look else {})},
        )
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def set_pick(home_id, aid, design_id, vid=FIRST, look=None):
    path, names, expression = _pick_update(vid, look)
    table().update_item(
        Key={"pk": f"HOME#{home_id}"}, UpdateExpression=expression,
        ConditionExpression=f"attribute_exists({path})",
        ExpressionAttributeNames={"#a": aid, **names},
        ExpressionAttributeValues={":d": design_id, ":f": False, **({":l": look} if look else {})},
    )


def later(home_id):
    """'Later' on the next-area card: hidden until the homeowner picks a design again."""
    table().update_item(Key={"pk": f"HOME#{home_id}"}, UpdateExpression="SET next_later = :t",
                        ExpressionAttributeValues={":t": True})


def adopt(user, designs):
    """Designs made as a guest join the account's home when it's saved (ADR-0017)."""
    designs = [d for d in designs or [] if not (d.get("prefs") or {}).get("not_home")]      # ADR-0070
    if not designs:
        return
    home_id = ensure(user)
    for d in designs:
        prefs = d.get("prefs") or {}
        if not prefs.get("area"):
            continue
        aid = area_id(prefs)
        table().update_item(Key={"pk": d["pk"]}, UpdateExpression="SET home_id = :h, area_id = :a",
                            ExpressionAttributeValues={":h": home_id, ":a": aid})
        add_version(home_id, aid, label_for(prefs))
        if d.get("status") == "done":
            auto_pick(home_id, aid, d["pk"][7:], look=d.get("look"))
    log("home_adopted", home=home_id[:8], designs=len(designs))


def ordered(home):
    """Areas oldest first; areas made in the same second go front, back, sides, strip, then named ones."""
    rank = {k: n for n, k in enumerate(["front", "back", "left", "right", "strip"])}
    return sorted((home or {}).get("areas", {}).items(),
                  key=lambda x: (int(x[1].get("created_at", 0)), rank.get(x[0], len(rank)), x[0]))


def pick_ids(home):
    return [v["pick"] for _, a in ordered(home) for v in views_of(a) if v["pick"]]


def _pick_info(pick, presign):
    import plan  # v24.3: a plant the pick keeps isn't one to carry to another area
    analysis = plan.public_analysis(pick)
    return {
        "id": pick["pk"][7:], "after_url": presign(pick["design_key"]) if pick.get("design_key") else None,
        "style": (pick.get("prefs") or {}).get("labels", {}).get("style", ""),
        "style_key": (pick.get("prefs") or {}).get("style", ""),
        "plants": [p.get("name") for p in analysis.get("plants") or [] if p.get("name") and not p.get("existing")][:8],
        "materials": [str(m) for m in analysis.get("materials") or []][:5],
        "created_at": int(pick.get("created_at", 0)),
    }


def public(home, picks, presign):
    """What the design page needs: every area, its views and their picks (picks: design id -> item).
    An area's own `pick` is its main view's, as before views."""
    if not home:
        return None
    areas = []
    for aid, a in ordered(home):
        views = []
        for v in views_of(a):
            pick = picks.get(v["pick"]) if v["pick"] else None
            views.append({"id": v["id"], "label": v["label"], "versions": v["versions"],
                          "pick": _pick_info(pick, presign) if pick else None})
        main = next((v["pick"] for v in views if v["pick"]), None)
        areas.append({
            "id": aid, "kind": a.get("kind", kind_of(aid)), "label": a.get("label") or AREAS.get(aid, aid),
            "versions": sum(v["versions"] for v in views), "connects_to": connects_to(aid, home),
            "views": views, "pick": main,
        })
    return {"id": home["pk"][5:], "name": home.get("name", "My home"), "next_later": bool(home.get("next_later")),
            "areas": areas}


def look_distance(a, b):
    """How many of the 64 bits differ between two photo fingerprints (photo_check.look)."""
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except (TypeError, ValueError):
        return 64


def guess_view(home, look):
    """The view a new photo was probably taken from: the closest picked view's
    photo, if it's close enough. None when nothing is close (or no fingerprint)."""
    if not look:
        return None
    best = None
    for aid, a in ordered(home):
        for v in views_of(a):
            if v["pick"] and v["look"]:
                d = look_distance(look, v["look"])
                if d <= LOOK_MATCH and (best is None or d < best[0]):
                    best = (d, aid, v["id"])
    return {"area": best[1], "view": best[2]} if best else None
