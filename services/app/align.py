"""Make the design image line up with the photo, pixel for pixel.

Gemini returns its own image size and shape, and can shift or zoom the scene
slightly while it redraws it. For a before/after slider that shows up as a
"jump". So the worker:

  1. prepare_base(): turns the cleaned photo into the one "before" image used
     everywhere (upright, RGB, long side at most 1600 px). Gemini gets this same
     image, and it is saved next to the design.
  2. match_to(): fits Gemini's output to exactly the base's size: centre-crops
     it to the same shape if needed, resizes it, then auto_align() finds the small
     zoom and shift that best lines up the edges (roof lines, windows, curb) and
     undoes it. Any thin border this uncovers is filled from the photo.

Pillow comes from a Lambda layer (scripts/build_layer.sh). ADR-0010.
"""
import io

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

MAX_SIDE = 1600
JPEG_QUALITY = 88
# Search range: Gemini's drift is a few percent at most. Anything bigger is a
# genuinely different picture, and forcing it would make things worse.
SCALES = [1 + i / 100 for i in range(-4, 5)]   # 0.96 .. 1.04
MAX_SHIFT = 0.05                                # 5% of the width/height
MIN_GAIN = 0.03                                 # must beat "no change" by 3%


def to_jpeg(image, quality=JPEG_QUALITY):
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality, optimize=False, progressive=True)
    return buffer.getvalue()


def prepare_base(photo_bytes, max_side=MAX_SIDE):
    """Returns (PIL image, JPEG bytes) of the photo every later step uses."""
    image = Image.open(io.BytesIO(photo_bytes))
    image.draft("RGB", (max_side, max_side))  # fast JPEG decode at reduced size
    image = ImageOps.exif_transpose(image).convert("RGB")
    if max(image.size) > max_side:
        scale = max_side / max(image.size)
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    return image, to_jpeg(image)


def _crop_to_shape(image, width, height):
    """Centre-crop to the width:height shape (no stretching)."""
    target = width / height
    current = image.width / image.height
    if abs(current - target) / target < 0.005:
        return image
    if current > target:   # too wide
        new_w = round(image.height * target)
        left = (image.width - new_w) // 2
        return image.crop((left, 0, left + new_w, image.height))
    new_h = round(image.width / target)
    top = (image.height - new_h) // 2
    return image.crop((0, top, image.width, top + new_h))


def _edges(image, width):
    small = image.convert("L").resize((width, round(image.height * width / image.width)), Image.BILINEAR)
    return small.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(1))


def _warp(image, scale, dx, dy, resample=Image.BILINEAR):
    """Zoom by `scale` about the centre and move by (dx, dy) pixels.

    A point at x in the output is taken from x' = (x - c) / scale + c - dx / scale
    in the input, which is what Image.transform's AFFINE data describes."""
    cx, cy = image.width / 2, image.height / 2
    a = 1 / scale
    data = (a, 0, cx - a * cx - dx * a, 0, a, cy - a * cy - dy * a)
    return image.transform(image.size, Image.AFFINE, data, resample=resample)


def _difference(base_edges, after_edges, scale, dx, dy):
    moved = _warp(after_edges, scale, dx, dy)
    # Ignore the outer 6%: a warp uncovers a border there, and the photo's
    # edges hold little that tells you how things line up.
    w, h = base_edges.size
    box = (round(w * 0.06), round(h * 0.06), round(w * 0.94), round(h * 0.94))
    return ImageStat.Stat(ImageChops.difference(base_edges.crop(box), moved.crop(box))).mean[0]


def auto_align(base, after):
    """Find the zoom and shift that line `after` up with `base` (same size).

    Coarse search on small edge maps, then a finer one around the best match.
    Returns {"scale", "dx", "dy", "gain"} in full-size pixels; scale 1, dx 0, dy 0
    when nothing clearly beats leaving it alone."""
    found = {"scale": 1.0, "dx": 0.0, "dy": 0.0, "gain": 0.0}
    coarse_w, fine_w = 160, 320
    b1, a1 = _edges(base, coarse_w), _edges(after, coarse_w)
    identity = _difference(b1, a1, 1.0, 0, 0)
    if identity <= 0:
        return found
    limit_x, limit_y = round(coarse_w * MAX_SHIFT), round(b1.height * MAX_SHIFT)
    best = (identity, 1.0, 0, 0)
    for scale in SCALES:
        for dx in range(-limit_x, limit_x + 1):
            for dy in range(-limit_y, limit_y + 1):
                d = _difference(b1, a1, scale, dx, dy)
                if d < best[0]:
                    best = (d, scale, dx, dy)
    # Refine at double size: half-pixel steps, quarter-percent zoom.
    b2, a2 = _edges(base, fine_w), _edges(after, fine_w)
    ratio = fine_w / coarse_w
    _, s0, x0, y0 = best
    fine_identity = _difference(b2, a2, 1.0, 0, 0)
    fine_best = (fine_identity, 1.0, 0.0, 0.0)
    for scale in [s0 + i / 400 for i in range(-2, 3)]:
        for i in range(-3, 4):
            for j in range(-3, 4):
                dx, dy = x0 * ratio + i * 0.5, y0 * ratio + j * 0.5
                d = _difference(b2, a2, scale, dx, dy)
                if d < fine_best[0]:
                    fine_best = (d, scale, dx, dy)
    d, scale, dx, dy = fine_best
    gain = (fine_identity - d) / fine_identity if fine_identity else 0
    if gain < MIN_GAIN:
        found["gain"] = round(gain, 3)
        return found
    full = base.width / fine_w
    return {"scale": round(scale, 4), "dx": round(dx * full, 1), "dy": round(dy * full, 1), "gain": round(gain, 3)}


def match_to(base, after_bytes):
    """Fit Gemini's output to the base photo. Returns (JPEG bytes, info)."""
    after = Image.open(io.BytesIO(after_bytes))
    after = ImageOps.exif_transpose(after).convert("RGB")
    original = after.size
    after = _crop_to_shape(after, base.width, base.height)
    cropped = after.size != original
    if after.size != base.size:
        after = after.resize(base.size, Image.LANCZOS)
    shift = auto_align(base, after)
    if shift["scale"] != 1.0 or shift["dx"] or shift["dy"]:
        rgba = after.convert("RGBA")
        moved = _warp(rgba, shift["scale"], shift["dx"], shift["dy"], resample=Image.BICUBIC)
        filled = base.convert("RGBA")
        filled.alpha_composite(moved)
        after = filled.convert("RGB")
    info = {"gemini_size": list(original), "cropped": cropped, "width": base.width, "height": base.height, **shift}
    return to_jpeg(after), info
