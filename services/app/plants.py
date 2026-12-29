"""Plants homeowners can choose, and what we know about each (ADR-0019).

The list lives in plants.psv next to this file: about 270 plants that grow in
Greater Sacramento, with water use from WUCOLS IV Region 2 (Central Valley),
invasive ratings from the Cal-IPC Inventory and pet safety from the ASPCA lists.
scripts/build_plants.py turns it into web/plants.json for the picker, so the
browser can search it with no server call.

A plant that isn't on the list can be typed in. Project Pass holders get it
checked by the text model (check_typed); the answer is saved as PLANT#<slug>
with status "pending", marked "checked by AI" until Grant approves it in admin,
and the next person who types it gets the saved answer at no cost.

This module also writes the short descriptions the image model needs: how a
plant looks in the design (look) and in each season (season_line, for the
four-seasons feature).
"""
import difflib
import re
from functools import lru_cache
from pathlib import Path

SOURCE = Path(__file__).with_name("plants.psv")
FIELDS = ("name", "botanical", "aka", "group", "type", "sun", "size", "leaf", "foliage", "bloom", "fall",
          "extra", "pet", "invasive", "water", "wucols")
MAX_CHOSEN = 8

WATER_LABELS = {
    "VL": "Very low water", "LO": "Low water", "M": "Moderate water", "H": "High water",
    "U": "Water use not rated", "NR": "Water use not rated", "NA": "Not suited to the Central Valley",
}
SUN_LABELS = {"sun": "full sun", "sun-part": "sun or part shade", "part": "part shade", "shade": "shade"}
TYPE_WORDS = {"groundcover": "groundcover", "grass": "ornamental grass", "lawn": "lawn"}
SEASON_MONTH = {"spring": 4, "summer": 8, "fall": 11, "winter": 1}
INVASIVE_LEVELS = ("high", "moderate", "limited", "watch")
# Bloom texts that already name the flower's shape ("lavender-blue whorls") don't need "flowers" after them.
SHAPES = {"spikes", "spike", "trumpets", "whorls", "bells", "candles", "clusters", "cluster", "daisies", "plumes",
          "heads", "globes", "balls", "brushes", "cups", "haze", "bracts", "stars", "fringe", "pipes", "buttons",
          "lace", "torches", "flags", "trumpet", "flowers", "blooms"}


def flower_text(what):
    return what if what.split()[-1].lower() in SHAPES else f"{what} flowers"


class PlantError(ValueError):
    """A choice we can't use; the message is shown to the homeowner."""


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:60]


def _key(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(text).lower().replace("×", "x")).split())


def _months(text):
    """'3-6 purple spikes' -> (3, 6, 'purple spikes'); '-' -> None."""
    text = (text or "").strip()
    if text in ("", "-"):
        return None
    match = re.match(r"^(\d{1,2})(?:-(\d{1,2}))?\s+(.+)$", text)
    if not match:
        raise ValueError(f"bad months field: {text!r}")
    start = int(match.group(1))
    end = int(match.group(2) or start)
    return {"from": start, "to": end, "what": match.group(3).strip()}


def in_months(span, month):
    if not span:
        return False
    a, b = span["from"], span["to"]
    return a <= month <= b if a <= b else month >= a or month <= b


def _parse(line):
    values = line.split("|")
    if len(values) != len(FIELDS):
        raise ValueError(f"{len(values)} fields in: {line[:60]}")
    p = dict(zip(FIELDS, (v.strip() for v in values)))
    height, _, width = p["size"].partition("x")
    plant = {
        "id": slug(p["name"]),
        "name": p["name"],
        "botanical": p["botanical"],
        "aka": [a.strip() for a in p["aka"].split(",") if a.strip() and a.strip() != "-"],
        "type": p["type"],
        "sun": p["sun"],
        "height": float(height),
        "width": float(width or 0),
        "leaf": p["leaf"],
        "foliage": p["foliage"],
        "bloom": _months(p["bloom"]),
        "fall": "" if p["fall"] == "-" else p["fall"],
        "extra": _months(p["extra"]),
        "pet": p["pet"],
        "invasive": "" if p["invasive"] == "-" else p["invasive"],
        "water": p["water"],
        "wucols": p["wucols"],
        "source": "list",
    }
    group = p["group"]
    if group == "W" and not rebate_ok(plant):
        group = "P"  # WUCOLS rates it higher than low: not a water-wise pick after all
    plant["group"] = group
    return plant


@lru_cache(maxsize=1)
def catalog():
    plants = []
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            plants.append(_parse(line))
    ids = [p["id"] for p in plants]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate plant names in plants.psv")
    return plants


@lru_cache(maxsize=1)
def by_id():
    return {p["id"]: p for p in catalog()}


@lru_cache(maxsize=1)
def _names():
    """Every name, nickname and botanical name -> plant id (first wins)."""
    names = {}
    for p in catalog():
        for text in [p["name"], p["botanical"], *p["aka"]]:
            names.setdefault(_key(text), p["id"])
        # "Lavandula x intermedia 'Grosso'" is also found as "lavandula x intermedia"
        names.setdefault(_key(p["botanical"].split("'")[0]), p["id"])
    return names


def find(text, cutoff=0.86):
    """The listed plant a homeowner or the planner means, or None. Exact names first,
    then a close spelling ("cleavland sage"). Nicknames shared by several plants
    ("lavender", "manzanita") return the first, which is fine for water and pet facts
    but not a confirmed match, so the picker shows all of them instead."""
    key = _key(text)
    if not key:
        return None
    names = _names()
    if key in names:
        return by_id()[names[key]]
    close = difflib.get_close_matches(key, names.keys(), n=1, cutoff=cutoff)
    return by_id()[names[close[0]]] if close else None


def rating(text):
    """The WUCOLS rating of a plant as the planner writes it ("Lomandra 'Breeze' (dwarf mat rush)"), or None. A cultivar we don't list has
    its kind's rating only when every listed plant of that kind has the same one: lavenders do, lomandras don't (v28.7)."""
    text = str(text or "")
    bare = re.sub(r"\(.*?\)", " ", text)
    for name in (text, bare, *re.findall(r"\((.*?)\)", text)):
        listed = find(name, cutoff=0.9)
        if listed:
            return listed["water"]
    kind = _key(re.sub(r"['\u2018\u201c\"].*?['\u2019\u201d\"](?=\s|$)", " ", bare))
    same = {p["water"] for p in catalog() if kind and kind in map(_key, [p["name"], *p["aka"]])}
    return same.pop() if len(same) == 1 else None


# ---------- facts shown to homeowners ----------

def rebate_ok(p):
    return p.get("water") in ("VL", "LO")


def water_label(p):
    return WATER_LABELS.get(p.get("water"), "Water use not rated")


def size_label(p):
    h, w = p.get("height") or 0, p.get("width") or 0

    def ft(x):
        return f"{x:g} ft" if x >= 1 else f"{round(x * 12)} in"
    if p.get("type") == "lawn":
        return "lawn"
    if p.get("type") == "tree":
        return f"{ft(h)} tree"
    return f"{ft(h)} × {ft(w)}" if w else ft(h)


def tags(p):
    out = [water_label(p)]
    if rebate_ok(p):
        out.append("Rebate OK")
    if p.get("pet") == "S":
        out.append("Pet safe")
    elif p.get("pet") == "T":
        out.append("Toxic to pets")
    if p.get("invasive"):
        out.append("Invasive" if p["invasive"] != "watch" else "Invasive watch list")
    return out


def warnings(p, prefs=None):
    """Plain-language cautions for this plant in this yard. Never blocks a choice."""
    prefs = prefs or {}
    out = []
    water = p.get("water")
    if water == "NA":
        out.append("WUCOLS lists it as not suited to the Central Valley.")
    elif water in ("M", "H"):
        out.append(f"{water_label(p)}: it won't count toward the lawn rebate.")
    elif p.get("source") == "ai":
        out.append("Its water use isn't checked yet, so it won't count toward the lawn rebate.")
    elif water in ("NR", "U", "", None):
        out.append("Its water use isn't rated, so it won't count toward the lawn rebate.")
    sun = prefs.get("sun")
    if sun == "full_sun" and p.get("sun") in ("part", "shade"):
        out.append(f"Prefers {SUN_LABELS[p['sun']]}; you said the yard gets full sun.")
    elif sun == "shade" and p.get("sun") == "sun":
        out.append("Needs full sun; you said the yard is mostly shade.")
    level = p.get("invasive")
    if level == "watch":
        out.append("On the California Invasive Plant Council's watch list.")
    elif level in INVASIVE_LEVELS:
        out.append(f"Rated {level} invasive in California by the California Invasive Plant Council.")
    wants_pet_safe = "pet_toxic" in (prefs.get("avoid") or []) or "pets" in (prefs.get("uses") or [])
    if p.get("pet") == "T" and wants_pet_safe:
        out.append("On the ASPCA list of plants toxic to cats or dogs.")
    if p.get("source") == "ai":
        out.append("We looked this one up with AI; YardViz hasn't checked these facts yet.")
    return out


def public(p):
    """What the picker shows (also the shape of web/plants.json entries)."""
    return {
        "id": p["id"], "name": p["name"], "botanical": p["botanical"], "aka": p.get("aka") or [],
        "group": p.get("group", "P"), "type": p.get("type", ""), "sun": p.get("sun", ""),
        "size": size_label(p), "water": p.get("water", ""), "pet": p.get("pet", "?"),
        "invasive": p.get("invasive", ""), "facts": facts(p), "tags": tags(p),
        **({"source": p["source"]} if p.get("source") != "list" else {}),
    }


def facts(p):
    parts = [p.get("botanical", ""), size_label(p), SUN_LABELS.get(p.get("sun"), "")]
    return " · ".join(x for x in parts if x)


# ---------- what the image model is told ----------

def look(p):
    """How this plant looks in the finished design, for the designer's brief."""
    kind = TYPE_WORDS.get(p.get("type"), p.get("type") or "plant")
    text = f"{p['name']} ({p['botanical']}): {kind}"
    if p.get("type") not in ("lawn",):
        text += f" about {size_label(p).replace(' tree', '')} at maturity"
    text += f", {p.get('foliage') or 'green'} leaves"
    bloom = p.get("bloom")
    if bloom:
        text += f", {flower_text(bloom['what'])}"
    return text[:240]


def season_line(p, season):
    """How the plant looks in a season here: one plain line, with the main change
    in capitals so the image model doesn't miss it (ADR-0019 test, Dec 2026)."""
    month = SEASON_MONTH[season]
    leaf = p.get("leaf", "E")
    parts = []
    if leaf == "LC":
        parts.append("green lawn, unchanged")
    elif leaf == "LW":
        parts.append({"winter": "TAN, DORMANT lawn", "fall": "green lawn starting to fade to tan",
                      "spring": "green lawn", "summer": "green lawn"}[season])
    elif leaf == "D":
        parts.append({"winter": "BARE branches, NO leaves", "fall": f"{(p.get('fall') or 'yellowing').upper()} leaves",
                      "spring": f"fresh {p.get('foliage')} leaves", "summer": f"{p.get('foliage')} leaves"}[season])
    elif leaf == "DS":
        parts.append({"summer": "leaves BROWN and dropping (summer-dormant)", "fall": "BARE branches",
                      "winter": "BARE branches", "spring": f"fresh {p.get('foliage')} leaves"}[season])
    elif leaf == "WD":
        parts.append("CUT BACK low or dormant, mostly bare stems" if season == "winter"
                     else f"{p.get('foliage')} leaves")
    elif leaf == "SD":
        parts.append("DRY, TAN and dormant" if season in ("summer", "fall") else f"{p.get('foliage')} leaves")
    elif leaf == "A":
        parts.append({"winter": "only small green seedlings", "spring": f"{p.get('foliage')} leaves",
                      "summer": "DRIED UP and gone to seed", "fall": "GONE (bare mulch)"}[season])
    elif leaf == "AW":
        parts.append("GONE (bare soil or mulch)" if season == "winter" else f"{p.get('foliage')} leaves")
    else:
        parts.append(f"{p.get('foliage')} leaves")
    blooming = in_months(p.get("bloom"), month)
    gone = any(w in parts[0] for w in ("BARE", "GONE", "DORMANT", "DRIED", "CUT BACK", "DRY,"))
    if blooming and not gone:
        parts.append(f"in bloom with {flower_text(p['bloom']['what'])}")
    elif p.get("bloom") and not gone and p.get("type") not in ("grass", "lawn"):
        parts.append("NO flowers")
    if in_months(p.get("extra"), month):
        parts.append(p["extra"]["what"])
    return f"{p['name']}: " + "; ".join(parts) + "; same size and place"


# ---------- choices in a design request ----------

def snapshot(p, prefs=None):
    """What a design keeps about a chosen plant: enough to brief the planner and the
    image model and to show it later, even if the list changes."""
    return {
        "id": p["id"], "name": p["name"][:80], "botanical": p["botanical"][:120],
        "look": look(p), "water": p.get("water", ""), "pet": p.get("pet", "?"),
        "sun": p.get("sun", ""), "type": p.get("type", ""), "source": p.get("source", "list"),
        "warnings": warnings(p, prefs)[:4],
    }


def resolve(ids, typed_lookup, prefs=None):
    """Chosen plant ids -> snapshots. typed_lookup(id) returns a typed plant saved
    by check_typed (or None). Raises PlantError for anything we can't use."""
    if ids in (None, ""):
        return []
    if not isinstance(ids, list) or len(ids) > MAX_CHOSEN:
        raise PlantError(f"Choose up to {MAX_CHOSEN} plants.")
    out, seen = [], set()
    for raw in ids:
        pid = str(raw.get("id") if isinstance(raw, dict) else raw)[:70]
        if pid in seen:
            continue
        seen.add(pid)
        plant = by_id().get(pid)
        if plant is None and pid.startswith("x-"):
            plant = typed_lookup(pid)
        if plant is None:
            raise PlantError("One of your plants isn't available any more. Please remove it and add it again.")
        out.append(snapshot(plant, prefs))
    return out


# ---------- typed-in plants checked by the text model ----------

TYPED_SYSTEM = (
    "You are a horticulturist in Sacramento, California (Central Valley, USDA zone 9b, hot dry summers, mild wet "
    "winters). Identify garden plants that homeowners type in and give honest facts. If you are not sure which "
    "plant is meant, say so. Answer with JSON only."
)
TYPED_QUESTION = (
    "A homeowner typed this plant name: {text}\n"
    "Return one JSON object with exactly these keys:\n"
    '"recognized": true only if you are confident which garden plant this is.\n'
    '"name": its usual common name. "botanical": botanical name with cultivar if given.\n'
    '"type": one of tree, shrub, perennial, grass, groundcover, succulent, vine, annual, lawn.\n'
    '"sun": one of sun, sun-part, part, shade. "height_ft", "width_ft": typical mature size here (numbers).\n'
    '"leaf": E evergreen, D deciduous, WD dies back in winter, SD summer-dormant, A cool-season annual, '
    "AW warm-season annual.\n"
    '"foliage": 2-4 words on leaf color and shape. "bloom": "<first month>-<last month> <flower color>" '
    'with months as numbers, or "-". "fall": fall leaf color or "-".\n'
    '"water": its WUCOLS Region 2 (Central Valley) water use if you know it: VL, LO, M or H; "U" if unsure.\n'
    '"pet_toxic": "yes", "no" or "unsure" (ASPCA toxic to cats or dogs).\n'
    '"invasive": "yes" if the California Invasive Plant Council lists it, "no" or "unsure".\n'
    '"note": one short sentence on growing it in Sacramento, or "".'
)


def check_typed(text, ask_json):
    """Ask the text model about a plant that isn't on our list. Returns a plant dict
    with source "ai", or None if it couldn't tell which plant was meant."""
    text = " ".join(str(text).split())[:60]
    answer = ask_json([], TYPED_SYSTEM, TYPED_QUESTION.format(text=text), max_tokens=500, temperature=0.0)
    if not isinstance(answer, dict) or answer.get("recognized") is not True:
        return None
    name = " ".join(str(answer.get("name") or text).split())[:60]
    botanical = " ".join(str(answer.get("botanical") or "").split())[:100]
    if not name or not botanical:
        return None
    listed = find(botanical, cutoff=0.92) or find(name, cutoff=0.95)
    if listed:
        return listed  # it's on our list after all, under another name
    try:
        height = max(0.1, min(150.0, float(answer.get("height_ft") or 0)))
        width = max(0.0, min(150.0, float(answer.get("width_ft") or 0)))
    except (TypeError, ValueError):
        height, width = 3.0, 3.0
    kind = str(answer.get("type", "")).lower()
    sun = str(answer.get("sun", "")).lower()
    leaf = str(answer.get("leaf", "")).upper()
    water = str(answer.get("water", "")).upper()
    try:
        bloom = _months(str(answer.get("bloom", "-"))[:60])
    except ValueError:
        bloom = None
    return {
        "id": "x-" + slug(botanical or name),
        "name": name, "botanical": botanical, "aka": [text] if _key(text) != _key(name) else [],
        "type": kind if kind in ("tree", "shrub", "perennial", "grass", "groundcover", "succulent", "vine",
                                 "annual", "lawn") else "plant",
        "sun": sun if sun in SUN_LABELS else "sun-part",
        "height": height, "width": width,
        "leaf": leaf if leaf in ("E", "D", "WD", "SD", "A", "AW") else "E",
        "foliage": " ".join(str(answer.get("foliage") or "green").split())[:40],
        "bloom": bloom, "fall": "" if str(answer.get("fall", "-")).strip() in ("", "-")
        else str(answer["fall"])[:30], "extra": None,
        "pet": {"yes": "T", "no": "?"}.get(str(answer.get("pet_toxic", "")).lower(), "?"),
        "invasive": "unconfirmed" if str(answer.get("invasive", "")).lower() == "yes" else "",
        # AI water ratings are never trusted for the rebate: shown, but not "Rebate OK".
        "water": "U", "water_ai": water if water in ("VL", "LO", "M", "H") else "",
        "note": str(answer.get("note") or "")[:200],
        "group": "P", "source": "ai",
    }


def typed_public(p):
    out = public(p)
    if p.get("source") == "ai":
        out["tags"] = [t for t in out["tags"] if t not in ("Water use not rated",)]
        ai_water = WATER_LABELS.get(p.get("water_ai") or "", "")
        out["tags"].insert(0, (ai_water + " (AI estimate)") if ai_water else "Water use not checked")
        if p.get("pet") == "T":
            out["tags"] = [t if t != "Toxic to pets" else "May be toxic to pets" for t in out["tags"]]
        if p.get("invasive") == "unconfirmed":
            out["tags"] = [t for t in out["tags"] if not t.startswith("Invasive")] + ["May be invasive"]
        out["note"] = p.get("note", "")
    return out
