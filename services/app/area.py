"""The area to redesign (ADR-0018).

The homeowner marks the parts of the yard to change (painted in the browser,
often starting from an automatic suggestion). The design worker then:

  * shows Gemini the marked area as a second image (overlay()), and
  * pastes the original photo back over everything outside it (composite()),
    so the house, garage, driveway, cars and the neighbours can't change,
    whatever the image model does.

Masks are stored as 8-bit greyscale PNGs, white = redesign. Polygons from the
automatic suggestion use [x, y] points normalised to 0-1000, like Gemini's.
Pillow comes from the Lambda layer (scripts/build_layer.sh).
"""
import base64
import binascii
import io
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter

MAX_SIDE = 2048
MIN_SIDE = 32
MIN_COVERAGE = 0.005      # at least half a percent of the photo
MAX_MASK_BYTES = 600_000  # decoded PNG
OVERLAY_GREEN = (52, 168, 103)
OVERLAY_RED = (225, 40, 40)          # the walk that stays open


class BadMask(ValueError):
    """The browser sent something that isn't a usable mask."""


def decode_mask(data):
    """A PNG (data URL or base64) from the browser -> (L image, PNG bytes, coverage 0-1).

    Painted pixels are opaque in the browser's canvas, so the alpha channel is
    the mask when there is one; otherwise brightness is."""
    text = str(data or "")
    if text.startswith("data:"):
        text = text.split(",", 1)[-1]
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as err:
        raise BadMask("not base64") from err
    if not raw or len(raw) > MAX_MASK_BYTES or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise BadMask("not a PNG of a sensible size")
    try:
        image = Image.open(io.BytesIO(raw))
        if max(image.size) > MAX_SIDE or min(image.size) < MIN_SIDE:
            raise BadMask("odd size")
        image.load()
    except (OSError, Image.DecompressionBombError) as err:
        raise BadMask("unreadable PNG") from err
    if "A" in image.getbands():
        mask = image.getchannel("A")
    else:
        mask = image.convert("L")
    mask = mask.point(lambda v: 255 if v >= 128 else 0)
    return mask, to_png(mask), coverage(mask)


def coverage(mask):
    histogram = mask.histogram()
    return sum(histogram[128:]) / max(1, mask.width * mask.height)


def to_png(mask):
    buffer = io.BytesIO()
    mask.save(buffer, "PNG", optimize=False)
    return buffer.getvalue()


def display_png(mask, color=OVERLAY_GREEN, alpha=110):
    """A see-through green version for the result page's "areas I marked" toggle."""
    small = mask.copy()
    small.thumbnail((1024, 1024))
    layer = Image.new("RGBA", small.size, color + (0,))
    layer.putalpha(small.point(lambda v: alpha if v >= 128 else 0))
    buffer = io.BytesIO()
    layer.save(buffer, "PNG", optimize=False)
    return buffer.getvalue()


def from_polygons(polygons, width, height):
    """Polygons of [x, y] points (0-1000) -> L mask of width x height."""
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    for polygon in polygons:
        points = [(x / 1000 * width, y / 1000 * height) for x, y in polygon]
        if len(points) >= 3:
            draw.polygon(points, fill=255)
    return mask


def fit(mask, size):
    """The mask at the base photo's size."""
    return mask if mask.size == size else mask.resize(size, Image.NEAREST)


def overlay(base, mask, color=OVERLAY_GREEN):
    """JPEG of the photo with the marked area tinted green (or another color) and outlined: Gemini's map."""
    mask = fit(mask, base.size)
    tint = Image.new("RGB", base.size, color)
    shaded = Image.composite(Image.blend(base, tint, 0.55), base, mask)
    edge = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(5)), mask)
    shaded.paste((255, 255, 255), mask=edge)
    buffer = io.BytesIO()
    shaded.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()


def blend_mask(mask, size, grow_up=0.05):
    """The soft-edged mask used to blend the design into the photo.

    New plants are often a little taller than the bed they stand in, so the
    marked area is extended upward by `grow_up` of the photo height before the
    edge is softened. Sideways and downward it grows only a few pixels."""
    mask = fit(mask, size)
    width, height = size
    grown = mask.copy()
    step = max(1, int(height * grow_up / 6))
    for i in range(1, 7):
        shifted = Image.new("L", size, 0)
        shifted.paste(mask, (0, -i * step))
        grown = ImageChops.lighter(grown, shifted)
    grown = grown.filter(ImageFilter.MaxFilter(5))
    radius = max(2, round(width * 0.006))
    return grown.filter(ImageFilter.GaussianBlur(radius))


def composite(base, design_jpeg, mask, grow_up=0.05):
    """Design inside the marked area, the original photo everywhere else. JPEG bytes."""
    design = Image.open(io.BytesIO(design_jpeg)).convert("RGB")
    if design.size != base.size:
        design = design.resize(base.size, Image.LANCZOS)
    blended = Image.composite(design, base, blend_mask(mask, base.size, grow_up))
    buffer = io.BytesIO()
    blended.save(buffer, "JPEG", quality=88, optimize=False, progressive=True)
    return buffer.getvalue()


def _bbox(points):
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _readings(raw, box):
    """Every way a model may have meant the points: [x, y] or [y, x], over the whole
    image or inside the box. Whole-image readings come first, so they win a tie."""
    swapped = [(b, a) for a, b in raw]
    yield raw
    yield swapped
    if box:
        x0, y0, x1, y1 = box
        for pts in (raw, swapped):
            yield [(x0 + x / 1000 * (x1 - x0), y0 + y / 1000 * (y1 - y0)) for x, y in pts]


KINDS = ("area", "plant", "walk", "garage_door", "front_door", "home", "next_house", "next_ground")
ID_PREFIX = {"area": "a", "plant": "p", "walk": "w", "garage_door": "g", "front_door": "d", "home": "h", "next_house": "n", "next_ground": "x"}
RULERS = ("garage_door", "front_door", "home", "next_house", "next_ground")   # measured from, never designed or kept (v25.3)
WALK_SHRINK = 5  # px of the 1024-px photo: a walk outline that spills onto lawn keeps less of it


WEED = re.compile(r"\bweeds?\b", re.IGNORECASE)


def clean_polygons(items, limit=24, max_plants=8, max_walks=4):
    """Gemini's segmentation answer -> [{"label", "points"}] as [x, y] over the image (0-1000).

    Each area comes with a box_2d [ymin, xmin, ymax, xmax] and a polygon. Models
    differ in how they write the polygon: [x, y] or [y, x] (Gemini 3.8 Flash sends
    [y, x], like its boxes), over the whole image or inside the box. The reading
    whose outline best matches the box is the one meant."""
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        box = None
        raw_box = item.get("box_2d")
        if isinstance(raw_box, list) and len(raw_box) == 4:
            try:
                y0, x0, y1, x1 = [float(v) for v in raw_box]
                if x1 > x0 and y1 > y0:
                    box = (x0, y0, x1, y1)
            except (TypeError, ValueError):
                box = None
        try:
            raw = [(float(p[0]), float(p[1])) for p in item.get("mask") or item.get("points") or []]
        except (TypeError, ValueError, IndexError):
            raw = []
        if len(raw) >= 3 and box:
            points = max(_readings(raw, box), key=lambda pts: _iou(_bbox(pts), box))
        elif len(raw) >= 3:
            points = raw
        elif box:
            x0, y0, x1, y1 = box
            points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        else:
            continue
        points = [(min(1000.0, max(0.0, x)), min(1000.0, max(0.0, y))) for x, y in points][:200]
        kind = str(item.get("kind", "")).lower()
        kind = kind if kind in KINDS else "area"
        if kind == "plant" and sum(1 for o in out if o["kind"] == "plant") >= max_plants:
            continue
        if kind == "walk" and sum(1 for o in out if o["kind"] == "walk") >= max_walks:
            continue
        if kind in RULERS and box:            # the box is what's measured
            x0, y0, x1, y1 = box
            points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if kind == "plant" and WEED.search(str(item.get("label", ""))):
            continue                          # v26.1: a weed in a dirt lot was kept, and drawn into the design
        default = {"area": "Yard area", "plant": "Plant", "walk": "Walk", "garage_door": "Garage door",
                   "front_door": "Front door", "home": "This home", "next_house": "Next house", "next_ground": "Next door"}[kind]
        out.append({"label": str(item.get("label") or default)[:60],
                    "kind": kind, "points": [[round(x), round(y)] for x, y in points]})
        if len(out) >= limit:
            break
    counts = {k: 0 for k in KINDS}
    for o in out:
        counts[o["kind"]] += 1
        o["id"] = ID_PREFIX[o["kind"]] + str(counts[o["kind"]])
    return _tell_apart(out)


def _tell_apart(items):
    """Three plants called "shrub" can't be kept or replaced one by one: say which is which."""
    groups = {}
    for o in items:
        groups.setdefault((o["kind"], o["label"].lower()), []).append(o)
    for same in groups.values():
        if len(same) > 1:
            same.sort(key=lambda o: sum(x for x, _ in o["points"]) / len(o["points"]))
            names = {2: ("left", "right"), 3: ("left", "middle", "right")}.get(
                len(same), [f"{i + 1} from the left" for i in range(len(same))])
            for o, where in zip(same, names):
                o["label"] = f"{o['label'][:60 - len(where) - 3]} ({where})"
    return items


def split(saved):
    """Saved suggestion -> (areas, plants). Suggestions saved before plants existed are all
    areas. Walks (v23.1) are in neither: see walks()."""
    areas, plants = [], []
    for i, item in enumerate(saved or []):
        item = dict(item)
        item.setdefault("kind", "area")
        if item["kind"] == "walk" or item["kind"] in RULERS:
            continue
        item.setdefault("id", ("p" if item["kind"] == "plant" else "a") + str(i + 1))
        (plants if item["kind"] == "plant" else areas).append(item)
    return areas, plants


WALK_GAP = 50     # of 1000: the front walks that stop short end 97 to 240 above the end of the lawn


def walk_ends_early(saved):
    """True when the walk to the front door stops inside the lawn or at the driveway, False when it reaches the end of
    the yard (the sidewalk), None when there is no walk or no yard to compare it with (v26.5)."""
    def ys(item):
        return [float(y) for _x, y in item.get("points") or []]
    items = [i for i in saved or [] if isinstance(i, dict) and ys(i)]
    walks = [i for i in items if i.get("kind") == "walk"]
    if not walks:
        return None
    end = max(max(ys(w)) for w in walks)
    # The yard beside it. A strip by the curb starts below the walk's end, so it isn't one.
    beside = [max(ys(a)) for a in items if a.get("kind", "area") == "area" and min(ys(a)) <= end]
    return max(beside) - end > WALK_GAP if beside else None


def to_frame(polygon, near=20):
    """An outline that stops just short of the photo's side runs to the side: the yard does too, and
    the gap showed as a blurred strip of the old lawn."""
    return [[0 if x <= near else 1000 if x >= 1000 - near else x, y] for x, y in polygon]


def has_strip_below(areas):
    """True when one yard area lies in front of the others with a gap (the sidewalk) between them:
    the planting strip along the curb."""
    spans = []
    for points in areas:
        mask = from_polygons([points], 200, 200)
        data, columns = mask.tobytes(), {}
        for x in range(200):
            rows = [y for y in range(200) if data[y * 200 + x]]
            if rows:
                columns[x] = (rows[0], rows[-1])
        spans.append(columns)
    for i, low in enumerate(spans):
        above = 0
        for x, (top, _bottom) in low.items():
            others = [s[x][1] for j, s in enumerate(spans) if j != i and x in s]
            if others and max(others) + 1 < top:
                above += 1
        if low and above >= 0.5 * len(low):
            return True
    return False


EYE_FT = 5.2           # how high a phone is held
LENS = 0.75            # focal length of a phone's main camera, as a share of the photo's long side
GARAGE_FT = (16.0, 8.5)    # width of a double and a single garage door
GARAGE_TALL_FT = 7.0
DOOR_TALL_FT = 6.8


def _ruler(saved, width, height):
    """(pixels per foot at the house, where the house meets the ground, the horizon) in pixels, or None."""
    def edges(item):
        xs, ys = [float(p[0]) for p in item["points"]], [float(p[1]) for p in item["points"]]
        return (max(xs) - min(xs)) / 1000 * width, (max(ys) - min(ys)) / 1000 * height, max(ys) / 1000 * height

    def per_foot(item):
        wide, tall, _ = edges(item)
        if item["kind"] == "front_door":
            return tall / DOOR_TALL_FT
        double = wide >= 1.6 * tall
        # Seen at an angle a door looks narrower; behind a car, shorter. The larger scale is right.
        return max(wide / GARAGE_FT[0 if double else 1], tall / GARAGE_TALL_FT)
    items = [i for i in saved or [] if isinstance(i, dict) and i.get("points")]
    doors = [i for i in items if i.get("kind") == "garage_door"] or [i for i in items if i.get("kind") == "front_door"]
    if not doors:
        return None
    ruler = max(doors, key=lambda i: edges(i)[0])
    scale, foot = per_foot(ruler), edges(ruler)[2]
    if scale < 4 or not 0.3 * height < foot < 0.95 * height:
        return None
    return scale, foot, foot - EYE_FT * scale


SIDE_YARD_FT = (4.0, 10.0)   # from a house to its lot line, when only the houses show where that is (our own numbers)
NARROW_FT = 16.0             # houses this close have only a strip between the driveway and the lot line


def _clip(points, inside, cross):
    """A polygon cut along one straight line."""
    out = []
    for a, b in zip(points, points[1:] + points[:1]):
        if inside(a):
            out.append(a)
        if inside(a) != inside(b):
            out.append(cross(a, b))
    return out


def _size(points):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


def centre_of(box):
    return (box[0] + box[2]) / 2


def trim_to_lot(saved, width, height):
    """The outlines without the ground that belongs next door (v28.1). A front lawn often runs on to the next house with no line to
    see, and the model outlines all of it: the design then planted next door, and that ground was in the size and the cost.
    Only on a side where a neighboring house shows, and only in a photo with a garage or front door to measure from.

    The lot line starts halfway between the two houses and runs toward the viewer, away from the middle of the photo. The strip past
    the driveway, on the side away from the front door, is left out as a whole when the houses stand close. What was cut off is saved
    as "next_ground", so the design can be checked for changes there."""
    items = [i for i in saved or [] if isinstance(i, dict) and i.get("points")]
    ruler = _ruler(items, width, height)
    boxes = {k: [_bbox(i["points"]) for i in items if i.get("kind") == k] for k in ("home", "next_house", "garage_door", "front_door")}
    if not ruler or not boxes["home"] or not boxes["next_house"] or any(i.get("kind") == "next_ground" for i in items):
        return saved
    scale, foot, horizon = ruler
    per_foot, middle = scale / width * 1000, 500.0
    foot, horizon = foot / height * 1000, horizon / height * 1000
    home = max(boxes["home"], key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    lines, strips = [], []
    for side in (-1, 1):
        def out(x):
            return x * side                      # grows away from the house on this side
        corner = home[0] if side < 0 else home[2]
        near = [b[2] if side < 0 else b[0] for b in boxes["next_house"] if out(centre_of(b)) > out(centre_of(home))]
        if not near:
            continue
        gap = max(0.0, min(out(x) for x in near) - out(corner))
        top = corner + side * min(max(gap / 2, SIDE_YARD_FT[0] * per_foot), SIDE_YARD_FT[1] * per_foot)
        if out(top) > out(middle):               # else the line would run in front of the house
            lines.append((side, top, (top - middle) / (foot - horizon)))
        garages, doors = boxes["garage_door"], boxes["front_door"]
        if garages and doors and gap <= NARROW_FT * per_foot:
            edge = max(out(b[2] if side > 0 else b[0]) for b in garages)
            if all(out((d[0] + d[2]) / 2) < min(out(b[0] if side > 0 else b[2]) for b in garages) for d in doors):
                strips.append((side, edge))
    kept, cut = [], []
    for item in saved:
        if not isinstance(item, dict) or item.get("kind", "area") != "area" or len(item.get("points") or []) < 3:
            kept.append(item)
            continue
        points = [(float(x), float(y)) for x, y in item["points"]]
        if any(min(x * side for x, _ in points) >= edge - 20 for side, edge in strips):
            cut.append(points)
            continue
        for side, top, slope in lines:
            def past(p, side=side, top=top, slope=slope):
                return (p[0] - top - slope * max(0.0, p[1] - foot)) * side

            def cross(a, b, past=past):
                share = past(a) / (past(a) - past(b))
                return a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share
            beyond = _clip(points, lambda p, past=past: past(p) > 0, cross)
            if len(beyond) >= 3 and _size(beyond) > 100:        # a sliver is only a loose outline
                cut.append(beyond)
                points = _clip(points, lambda p, past=past: past(p) <= 0, cross)
        if len(points) >= 3 and _size(points) > 300:
            kept.append({**item, "points": [[round(x), round(y)] for x, y in points]})
    # The model may leave the neighbor's lawn out by itself. It is then taken from the boxes, so that changes there still show.
    low = max((y for i in kept if isinstance(i, dict) and i.get("kind", "area") == "area" for _x, y in i["points"]), default=0)
    for side, edge in strips:
        if low - foot > 40 and not any(min(x * side for x, _ in p) >= edge - 20 for p in cut):
            near = min((b[2] if side < 0 else b[0] for b in boxes["next_house"] if ((b[0] + b[2]) / 2 - centre_of(home)) * side > 0),
                       key=lambda x: x * side)
            end = 0 if side < 0 else 1000
            if abs(end - near) > 40:
                cut.append([(near, foot + 5), (end, foot + 5), (end, low), (near, low)])
    if not cut or not any(isinstance(i, dict) and i.get("kind", "area") == "area" for i in kept):
        return saved                             # nothing left to design: the boxes were wrong
    return kept + [{"label": "Next door", "kind": "next_ground", "id": f"x{n}", "points": [[round(x), round(y)] for x, y in p]}
                   for n, p in enumerate(cut, 1)]


def ground_sqft(saved, width, height):
    """Square feet of the yard areas, measured from the photo, or None without a garage or front door.

    A door's real size gives feet per pixel at the house. Seen from eye height, that and the door's
    foot give the horizon, and with the horizon every pixel of ground has a known size. Asking a
    model for the number gave 1,000 for five different homes, and 240 for a bare lot of about 1,500."""
    items = [i for i in saved or [] if isinstance(i, dict)]
    yards = [i["points"] for i in items if i.get("kind", "area") == "area" and len(i.get("points") or []) >= 3]
    ruler = _ruler(items, width, height)
    if not ruler or not yards:
        return None
    scale, _foot, horizon = ruler
    lens = LENS * max(width, height)
    nearest = 0.85 * EYE_FT * scale               # nothing beyond the house: far ground is all rounding error
    w, h = 1000, round(1000 * height / width)
    cell = width / w
    data = from_polygons([[(float(x), float(y)) for x, y in p] for p in yards], w, h).tobytes()
    total = 0.0
    for y in range(h):
        below = (y + 0.5) * cell - horizon
        cells = data.count(b"\xff", y * w, (y + 1) * w)
        if cells and below > 0:
            total += cells * cell ** 2 * lens * EYE_FT ** 2 / max(below, nearest) ** 3
    return round(total, -1) if 50 <= total <= 8000 else None


def sqft_range(saved, width, height, check=None):
    """(low, high) around the measured size, or None. check: the photo check's own (low, high), judged on this lot only.
    v28: outlines that ran on into the neighbor's lawn doubled a yard and its cost, so far above that range they don't count.
    v28.3: outlines that trim_to_lot has cut do count. A wide new-build front yard measured 790 sq ft; the photo check said 270 to 360."""
    size = ground_sqft(saved, width, height)
    trimmed = any(isinstance(i, dict) and i.get("kind") == "next_ground" for i in saved or [])
    if size and not trimmed and check and check[0] and check[1] and size > 1.5 * float(check[1]):   # saved numbers come back as Decimal
        return int(check[0]), int(check[1])
    return (int(round(size * 0.75, -1)), int(round(size * 1.25, -1))) if size else None


def walks(saved):
    """The existing walks, landings and steps found in the photo (v23.1): kept as they are."""
    return [dict(item) for item in saved or [] if isinstance(item, dict) and item.get("kind") == "walk"
            and len(item.get("points") or []) >= 3]


def walk_across(polygons):
    """(left, right) of a front walk that runs from side to side in the photo, as one along the house does. None for one that comes toward
    the street, or a landing."""
    points = [p for shape in polygons or [] for p in shape]
    if not points:
        return None
    left, right = min(p[0] for p in points), max(p[0] for p in points)
    height = max(p[1] for p in points) - min(p[1] for p in points)
    return (left, right) if right - left >= 150 and right - left > 2 * height else None


def walk_mask(polygons, width, height):
    """The walks, pulled in a few pixels from their outline so a loose outline keeps no lawn."""
    mask = from_polygons(polygons, width, height)
    size = max(3, round(WALK_SHRINK * width / 1024) * 2 + 1)
    return mask.filter(ImageFilter.MinFilter(size))


def keep_original(base, design_jpeg, keep_mask):
    """Paste the photo back over the plants the homeowner kept. JPEG bytes."""
    design = Image.open(io.BytesIO(design_jpeg)).convert("RGB")
    if design.size != base.size:
        design = design.resize(base.size, Image.LANCZOS)
    soft = fit(keep_mask, base.size).filter(ImageFilter.MaxFilter(5))
    soft = soft.filter(ImageFilter.GaussianBlur(max(1, round(base.width * 0.003))))
    blended = Image.composite(base, design, soft)
    buffer = io.BytesIO()
    blended.save(buffer, "JPEG", quality=88, optimize=False, progressive=True)
    return buffer.getvalue()


def changed_area(before, design, threshold=28, max_share=0.7):
    """Where a design differs from the photo: the part it changed, as an L mask.

    For designs with no marked area ("Let YardViz decide"), this is what may
    change when the homeowner swaps plants later (ADR-0019). None when nothing
    differs, or when almost everything does (the image model redrew the whole
    scene and the mask would mean nothing)."""
    if before.size != design.size:
        before = before.resize(design.size, Image.LANCZOS)
    small = (max(64, design.width // 4), max(64, design.height // 4))
    a = before.convert("L").resize(small).filter(ImageFilter.GaussianBlur(2))
    b = design.convert("L").resize(small).filter(ImageFilter.GaussianBlur(2))
    diff = ImageChops.difference(a, b).point(lambda v: 255 if v >= threshold else 0)
    diff = diff.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(9))  # drop specks, then grow
    share = sum(diff.histogram()[128:]) / (small[0] * small[1])
    if share == 0 or share > max_share:
        return None
    return diff.resize(design.size, Image.BILINEAR)


# v29.1 (ADR-0056): the same rule as web/keep.js. A tree could be on the keep list and be replaced, and the drawing was told both.
_KIND = re.compile(r"\b(tree|oak|pine|palm|redwood|maple|cedar|cypress|shrub|bush|hedge|rose|vine|cactus|succulent|grass|flower)(?:e?s)?\b", re.IGNORECASE)
_SAME = {**dict.fromkeys(("oak", "pine", "palm", "redwood", "maple", "cedar", "cypress"), "tree"), "bush": "shrub", "hedge": "shrub"}
_WHERE = re.compile(r"\b(?:by|near|beside|behind|under|at|in front|next to|along)\b", re.IGNORECASE)


def _plant_kind(text):
    m = _KIND.search(_WHERE.split(str(text))[0])
    return _SAME.get(m.group(1).lower(), m.group(1).lower()) if m else ""


def kept_names(names, plants, replaced_ids):
    """The keep list without names whose every matching plant is being replaced."""
    def middle(p):
        xs = [float(x) for x, _ in p.get("points") or []]
        return (min(xs) + max(xs)) / 2 if xs else 500

    def gone(name):
        kind, left, right = _plant_kind(name), re.search(r"\bleft\b", name, re.IGNORECASE), re.search(r"\bright\b", name, re.IGNORECASE)
        meant = [p for p in plants if kind and _plant_kind(p.get("label")) == kind
                 and not (left and not right and middle(p) > 550) and not (right and not left and middle(p) < 450)]
        return bool(meant) and all(p["id"] in replaced_ids for p in meant)
    return [n for n in names if not gone(str(n))]
