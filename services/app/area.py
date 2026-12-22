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

from PIL import Image, ImageChops, ImageDraw, ImageFilter

MAX_SIDE = 2048
MIN_SIDE = 32
MIN_COVERAGE = 0.005      # at least half a percent of the photo
MAX_MASK_BYTES = 600_000  # decoded PNG
OVERLAY_GREEN = (52, 168, 103)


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


def overlay(base, mask):
    """JPEG of the photo with the marked area tinted green and outlined: Gemini's map."""
    mask = fit(mask, base.size)
    tint = Image.new("RGB", base.size, OVERLAY_GREEN)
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


def clean_polygons(items, limit=12):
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
        out.append({"label": str(item.get("label") or "Yard area")[:60],
                    "points": [[round(x), round(y)] for x, y in points]})
        if len(out) >= limit:
            break
    return out
