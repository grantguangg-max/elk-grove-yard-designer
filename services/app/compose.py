"""How faithful is the model's picture to the photo? (ADR-0032)

The homeowner sees the picture as the model drew it. Up to v25.5 parts of the photo were pasted
back over it to protect the house, the paving and the kept plants. With Nano Banana 3 those
came back right by themselves, and the pasting was what went wrong: half a tree, floating
leaves, a white patch in the sky. So nothing is mixed any more. This module only measures:

- moved():      the scene was drawn in another place or size
- edges:        whether the lines outside the yard (roof, windows, fences, curb) are where they were
- covered:      how much of the photo is paving with something solid standing on it
- gone:         kept plants that were replaced by something else
- hidden:       kept plants whose upper half stands behind something new; half_hidden: perhaps, the reviewer decides
- part_changed: kept plants of which the lower half looks different, for whatever reason
- new_paving:   how much of the photo is smooth new concrete where the yard was
- garage:       True when the garage door is as it was, False when something hides it
- walk_lost:    how much of a side yard's own walk has something else on it
- front_walk:   the same for the walk to a front door, only where it was bare in the photo
- lawn:         how much of the yard is lawn in the picture
- old_ground:   how much of the yard still has the ground of the photo (bare dirt left as it was)

The worker turns the answers into a pass, or into one more drawing that fixes what is wrong.

Pillow only (the Lambda layer has no numpy), at a quarter of the photo's size.
"""
import io

from PIL import Image, ImageChops, ImageFilter, ImageStat

import align
import area
import paving

Q = paving.Q
DIFF = 26              # colour difference (0-255, lightly blurred) that counts as a change
YARD_GROW = 5          # cells of 4 x 4 px: the yard's outlines are a little loose
MAX_SHIFT = 0.035      # the picture sat more than 3.5% off, or
MAX_ZOOM = 0.03        # more than 3% larger or smaller: the scene was redrawn elsewhere
COLOUR_OFF = 5         # typical difference per channel (0-255) before the picture's colours are fitted

# Measured on 32 saved pictures (December 2026). Edges outside the yard: 0.81 to 1.00 when the scene
# was right, 0.25 to 0.53 when it had been redrawn. Paving under a solid patch, as a share of the photo:
# up to 0.0073 when nothing was wrong (leaves leaning over an edge don't make a patch), 0.0148 to 0.045
# when plants stood on the driveway or a walk was gone. A share of all the paving doesn't work: one house
# had its whole driveway planted over, and with the street in the photo that was only 9% of the paving.
EDGES_GOOD, EDGES_BAD = 0.75, 0.60
PAVING_CLEAR, PAVING_COVERED = 0.008, 0.012
# A kept plant that was replaced: its own lines are gone and most of it has another colour.
# One line for each way it shows: other lines, or other lines and nearly all of it another colour.
GONE, GONE_CELLS = ((0.25, 0.5), (0.40, 0.7)), 300
# A new tree before a kept plant (v26.7) hides its upper half; low plants before it only change the lower half. Upper half
# of the stucco house's bush: in full view lines 0.99, changed 0; behind a redbud 0.47 and 0.53, 0.29 and 0.82. Nothing that
# was still in view in about 40 pictures came near that. With 0.15 to 0.4 changed it was a new tree over one side of a shrub three
# times, and once only brighter light: then the reviewer has to have seen it too.
HIDDEN_LINES, HIDDEN, HALF_HIDDEN, HIDDEN_CELLS = 0.55, 0.40, 0.15, 150
# The lower half of a kept plant looks different (v27): cut back, partly another plant, or only low plants before it. The
# reviewer says which. A bush whose lower half became a hedge: lines 0.34, changed 0.42; one cut back: 0.17 and 0.39.
# The nearest that were intact: 0.55 and 0.15, 0.80 and 0.34.
PART_LINES, PART_CHANGED = 0.45, 0.30
# A new walk over the lawn: 0.012 to 0.014 of the photo, big pavers 0.007, all other pictures up to 0.0004. River
# rock, agaves and lavender are as gray as concrete, but never as smooth.
NEW_PAVING, SMOOTH = 0.003, 18
# The same grain in the same place is old ground. Designs that replace everything: 0 to 0.09 of the yard; a back
# yard whose dirt was left between the new beds: 0.70. In tiles, because a tint over old dirt changes its colour.
GROUND_LEFT, TILE, TILE_SAME, TILES, GRAIN = 0.35, 24, 0.6, 6, 6
# The garage door, without the plants that already stood before it. As it was: lines 0.87 to 1.00, changed up to 0.07.
# With plants drawn in front of it: lines 0.17 to 0.30, changed 0.43 to 0.45. In between the reviewer decides.
GARAGE_SAME, GARAGE_HIDDEN, GARAGE_CELLS = (0.80, 0.15), (0.50, 0.25), 200
# Green, even ground in one piece. Designs with a lawn: 0.15 to 0.66 of the yard. Without one: up to 0.02.
LAWN_GONE = 0.06
# A side yard's own walk, as a share of that walk (v27). Not measured on many pictures yet.
WALK_LOST = 0.10
# The walk to a front door is narrow and its outline loose (v29.5), so only the part that is bare paving in the photo counts. One house,
# 35 pictures, a tight and a very loose outline: 0.61 to 0.88 with plants or a fountain across it, up to 0.44 with plants leaning over it.
# A real yard: 0.546 was clearly covered (v29.7). SOME: enough to name the walk when a check fails.
FRONT_WALK_LOST, FRONT_WALK_SOME, FRONT_WALK_CELLS = 0.50, 0.30, 40
# In warm evening light no paving is gray, and a walk seen at a low angle is only a few cells high. Then it is compared with the color of the
# driveway before the garage door, on a larger picture. The same 3 buried pictures: 0.56 to 0.61, the real one it was made for 0.71; open or with
# plants leaning over it: up to 0.42. Half buried ones lie between (0.44 to 0.54) and pass.
WALK_WIDTH, WALK_TINT, WALK_DARK, WALK_MOVED, WALK_PIXELS = 768, 0.03, 0.45, 45, 300
# New plants on the neighbor's lawn (v28.1), as a share of that lawn: 0.14 and 0.17 where a row of shrubs or an olive tree was
# planted there, 0 in two drawings of the same yard that left it alone.
NEXT_DOOR, NEXT_DOOR_CELLS = 0.06, 150
# A long, narrow, bright band where the yard was: a strip of concrete along a bed (v28.1). As a share of the photo's width: 0.233 for
# the one strip seen, up to 0.047 in 11 others. STRIP_THICK is a share of the width too: gravel and patios are wider.
STRIP_LONG, STRIP_THICK, STRIP_FULL = 0.08, 0.017, 0.9
# A correction of a finished drawing may take a few plants away, not the garden: the share of what the first drawing changed in the yard that
# looks like the photo again after the correction. 38 saved corrections: 0.59, 0.71 and 0.94 for three emptied ones, up to 0.12 for 33 good
# ones. A fourth was emptied down to mulch on a yard of bare dirt (0.06), so the green that is gone counts too: 0.53 there, 0.71
# and 0.63 in two of the others, up to 0.25 in the good ones. A small garden has few green cells (about 300).
EMPTIED, GREEN_LOST, EMPTIED_CELLS, GREEN_CELLS = 0.50, 0.35, 400, 200
GRAY = 24              # the most a colour of bare concrete differs from another, in sun or in shade
PAVING_CELLS = 400     # less paving than this (0.8% of a photo) says nothing


def _small(image):
    w, h = image.width // Q, image.height // Q
    return image.crop((0, 0, w * Q, h * Q)).reduce(Q)


def _count(mask):
    return sum(mask.histogram()[128:])


def _changed(a, b):
    """L mask of what differs between two small RGB images, without thin edges and specks."""
    soft = ImageFilter.GaussianBlur(1)
    r, g, bl = ImageChops.difference(a.filter(soft), b.filter(soft)).split()
    diff = ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v > DIFF else 0)
    return diff.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(5))


def match_colour(base, design_jpeg, yard_polygons=None):
    """Gemini often "improves" a real phone photo: it takes out a blue cast or lifts the haze. Every
    pixel then differs from the photo, and nothing can be compared. Fit one straight line
    per colour channel on what should be the same (everything but the yard) and put the design
    back into the photo's own light. JPEG bytes, unchanged when the two already agree."""
    design = Image.open(io.BytesIO(design_jpeg)).convert("RGB")
    if design.size != base.size:
        design = design.resize(base.size, Image.LANCZOS)
    a, b = _small(base).filter(ImageFilter.GaussianBlur(1)), _small(design).filter(ImageFilter.GaussianBlur(1))
    skip = area.from_polygons(yard_polygons or [], a.width, a.height).filter(ImageFilter.MaxFilter(11)).tobytes()
    pa, pb = a.tobytes(), b.tobytes()
    cells = [i for i in range(0, a.width * a.height, 3) if not skip[i]]
    if len(cells) < 500:
        return design_jpeg
    lines, before, after = [], 0.0, 0.0
    for c in range(3):
        pairs = [(pb[3 * i + c], pa[3 * i + c]) for i in cells]
        gain, offset = 1.0, 0.0
        for limit in (None, 30, 18):          # what still differs after the first fit is a real change: leave it out
            used = pairs if limit is None else [(x, y) for x, y in pairs if abs(gain * x + offset - y) <= limit]
            if len(used) < 300:
                break
            n = len(used)
            mx, my = sum(x for x, _ in used) / n, sum(y for _, y in used) / n
            var = sum((x - mx) ** 2 for x, _ in used)
            if var < 25 * n:                   # nearly one flat colour: nothing to fit a line to
                return design_jpeg
            gain = min(1.7, max(0.6, sum((x - mx) * (y - my) for x, y in used) / var))
            offset = my - gain * mx
        order = sorted(abs(x - y) for x, y in pairs)
        fitted = sorted(abs(gain * x + offset - y) for x, y in pairs)
        before, after = before + order[len(order) // 2], after + fitted[len(fitted) // 2]
        lines.append((gain, offset))
    if before < 3 * COLOUR_OFF or after > 0.6 * before:
        return design_jpeg
    table = [min(255, max(0, round(gain * v + offset))) for gain, offset in lines for v in range(256)]
    buffer = io.BytesIO()
    design.point(table).save(buffer, "JPEG", quality=92, optimize=False)
    return buffer.getvalue()


def moved(base, fit):
    """True when the scene was drawn somewhere else (see align.match_to for `fit`)."""
    return (abs(fit["dx"]) > MAX_SHIFT * base.width or abs(fit["dy"]) > MAX_SHIFT * base.height
            or abs(fit["scale"] - 1) > MAX_ZOOM)


def _agree(a, b, mask):
    """Correlation of two edge maps inside `mask`: 1 is the same lines, about 0 is unrelated."""
    va, vb = ImageStat.Stat(a, mask).var[0], ImageStat.Stat(b, mask).var[0]
    both = ImageStat.Stat(Image.blend(a, b, 0.5), mask).var[0] * 4        # var(a + b) = var a + var b + 2 cov
    return (both - va - vb) / 2 / max(1e-6, (va * vb) ** 0.5)


def _old_ground(a, b, lot):
    """Share of the yard's tiles that still show the photo's own ground. None when the yard is too small."""
    ga, gb, total, same = a.convert("L"), b.convert("L"), 0, 0
    for y in range(0, a.height - TILE + 1, TILE):
        for x in range(0, a.width - TILE + 1, TILE):
            tile = (x, y, x + TILE, y + TILE)
            part = lot.crop(tile)
            if _count(part) < 0.7 * TILE * TILE:
                continue
            old, new = ga.crop(tile), gb.crop(tile)
            grain, grain_new = ImageStat.Stat(old, part).var[0], ImageStat.Stat(new, part).var[0]
            if grain < GRAIN:                      # smooth to begin with: it can't be told from new smooth ground
                continue
            total += 1
            # New paving is so smooth that comparing its grain means nothing: that is new ground.
            same += grain_new > 0.1 * grain and _agree(old, new, part) > TILE_SAME
    return round(same / total, 3) if total >= TILES else None


def _garage(ea, eb, changed, doors, plants):
    """True: the door is as it was. False: something hides it. None: too small to tell, or in between."""
    door = area.from_polygons(doors, *ea.size)
    if plants:
        door = ImageChops.subtract(door, area.from_polygons(plants, *ea.size))
    door = door.filter(ImageFilter.MinFilter(3))
    cells = _count(door)
    if cells < GARAGE_CELLS:
        return None
    lines, other = _agree(ea, eb, door), _count(ImageChops.darker(door, changed)) / cells
    if lines >= GARAGE_SAME[0] and other <= GARAGE_SAME[1]:
        return True
    return False if lines < GARAGE_HIDDEN[0] and other > GARAGE_HIDDEN[1] else None


def _lawn(b, lot):
    """Share of the yard that is mowed lawn: green, and even over a few feet, which shrubs and drifts of plants aren't."""
    soft = b.filter(ImageFilter.BoxBlur(2))
    red, green, blue = soft.split()
    light = soft.convert("L")
    uneven = ImageChops.subtract(light.filter(ImageFilter.MaxFilter(7)), light.filter(ImageFilter.MinFilter(7)))
    grass = ImageChops.darker(ImageChops.subtract(green, blue).point(lambda v: 255 if v >= 28 else 0),
                              ImageChops.subtract(red, green).point(lambda v: 255 if v <= 6 else 0))
    grass = ImageChops.darker(ImageChops.darker(grass, uneven.point(lambda v: 255 if v <= 26 else 0)), lot)
    grass = grass.filter(ImageFilter.MinFilter(9)).filter(ImageFilter.MaxFilter(9))
    return round(_count(grass) / max(1, _count(lot)), 3)


def _new_paving(b, paved_now, paved_before, lot, changed):
    """Share of the photo that is smooth concrete now, inside the yard, where there was none."""
    new = ImageChops.subtract(ImageChops.darker(paved_now, lot), paved_before.filter(ImageFilter.MaxFilter(9)))
    new = ImageChops.darker(ImageChops.darker(new, changed), _smooth(b)).filter(ImageFilter.MinFilter(5))
    return round(_count(new) / (b.width * b.height), 4)


def _strip(base, design, yard_polygons):
    """How long the longest narrow band of new light paving is, as a share of the photo's width."""
    half = max(1, round(base.width / 724))
    a, b = (im.crop((0, 0, im.width // half * half, im.height // half * half)).reduce(half) for im in (base, design))
    w, h = a.size
    before, after, lot = a.convert("L").tobytes(), b.convert("L").tobytes(), area.from_polygons(yard_polygons, w, h).tobytes()
    r, g, bl = b.split()
    tint = ImageChops.subtract(ImageChops.lighter(ImageChops.lighter(r, g), bl), ImageChops.darker(ImageChops.darker(r, g), bl)).tobytes()
    light = [lot[i] and after[i] >= 165 and tint[i] <= 55 and after[i] - before[i] >= 45 for i in range(w * h)]
    runs, thick, thickest = set(), set(), STRIP_THICK * w
    for x in range(w):
        y = 0
        while y < h:
            top = y
            while y < h and light[y * w + x]:
                y += 1
            if y - top >= 2:
                runs.update((x, k) for k in range(top, y))
            if y - top > thickest:
                thick.add((x, top))
            y += 1
    longest = 0
    while runs:
        todo, columns, wide_ones = [runs.pop()], set(), set()
        while todo:
            x, y = todo.pop()
            columns.add(x)
            if (x, y) in thick:
                wide_ones.add(x)
            for near in ((x + i, y + j) for i in (-2, -1, 0, 1, 2) for j in (-1, 0, 1)):
                if near in runs:
                    runs.remove(near)
                    todo.append(near)
        wide = max(columns) - min(columns) + 1
        if len(columns) >= STRIP_FULL * wide and len(wide_ones) <= 0.1 * wide:     # else part of a gravel bed or a patio
            longest = max(longest, wide)
    return round(longest / w, 3)


def _still_bare(a, b):
    """Gray ground that only has other light on it (v28): a patio in more sun counted as covered. It is still gray, and lighter
    than in the photo; in new shade it is darker, but as smooth as before. Leaves and flowers on it are neither."""
    soft = b.filter(ImageFilter.BoxBlur(1))
    red, green, blue = soft.split()
    most, least = ImageChops.lighter(ImageChops.lighter(red, green), blue), ImageChops.darker(ImageChops.darker(red, green), blue)
    gray = ImageChops.subtract(most, least).point(lambda v: 255 if v <= GRAY else 0)
    lighter = ImageChops.subtract(soft.convert("L"), a.filter(ImageFilter.BoxBlur(1)).convert("L")).point(lambda v: 255 if v else 0)
    return ImageChops.darker(gray, ImageChops.lighter(lighter, _smooth(b)))


def _smooth(b):
    light = b.convert("L")
    grain = ImageChops.subtract(light.filter(ImageFilter.MaxFilter(3)), light.filter(ImageFilter.MinFilter(3)))
    return grain.filter(ImageFilter.MedianFilter(5)).point(lambda v: 255 if v <= SMOOTH else 0)


def _walk_lost(changed, walk):
    """Share of a walk with something else on it. Its rim is left out, where outlines are loose and leaves lean over."""
    inside = walk.filter(ImageFilter.MinFilter(3))
    if _count(inside) < GONE_CELLS:
        return None
    return round(_count(ImageChops.darker(inside, changed).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3)))
                 / _count(inside), 3)


def _front_walk(a, covered, walk):
    """Share of the bare paving inside the walk's outline with something else on it. None when too little of it is bare."""
    red, green, blue = a.filter(ImageFilter.BoxBlur(1)).split()
    most, least = ImageChops.lighter(ImageChops.lighter(red, green), blue), ImageChops.darker(ImageChops.darker(red, green), blue)
    gray = ImageChops.subtract(most, least).point(lambda v: 255 if v <= GRAY else 0)
    bare = ImageChops.darker(ImageChops.darker(walk, gray), _smooth(a))
    cells = _count(bare)
    return round(_count(ImageChops.darker(bare, covered)) / cells, 3) if cells >= FRONT_WALK_CELLS else None


def _median(band, mask):
    counts, seen = band.histogram(mask), 0
    for value, n in enumerate(counts):
        seen += n
        if 2 * seen >= sum(counts):
            return value


def _tinted(image, paving_color):
    """Where an image has the driveway's color, in sun or in light shade."""
    total, out = sum(paving_color), bytearray(image.width * image.height)
    low, high = ([c / total + side * WALK_TINT for c in paving_color] for side in (-1, 1))
    pixels = image.tobytes()
    for i in range(len(out)):
        rgb = pixels[3 * i:3 * i + 3]
        light = sum(rgb)
        if light > WALK_DARK * total and all(lo * light <= v <= hi * light for lo, v, hi in zip(low, rgb, high)):
            out[i] = 255
    return Image.frombytes("L", image.size, bytes(out))


def _walk_by_driveway(base, design, walks, garage):
    """The same share, for a walk that isn't gray in the photo: it looks like the driveway, and what covers it doesn't."""
    if not garage:
        return None
    size = (WALK_WIDTH, round(base.height * WALK_WIDTH / base.width))
    a, b = (im.resize(size, Image.BOX if base.width >= WALK_WIDTH else Image.BILINEAR).filter(ImageFilter.BoxBlur(1)) for im in (base, design))
    left, top, right, bottom = max((area._bbox(g) for g in garage), key=lambda x: (x[2] - x[0]) * (x[3] - x[1]))
    x0, x1 = left + 0.25 * (right - left), right - 0.25 * (right - left)
    y0, y1 = bottom + 0.12 * (bottom - top), min(1000, bottom + 0.5 * (bottom - top))
    drive = area.from_polygons([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]], *size)
    walk = area.from_polygons(walks, *size)
    box = walk.getbbox()
    if not box or y1 <= y0 or _count(drive) < WALK_PIXELS:
        return None
    color = [_median(band, drive) for band in a.split()]
    if not sum(color):
        return None
    a, b, walk = a.crop(box), b.crop(box), walk.crop(box)
    bare = ImageChops.darker(walk, _tinted(a, color))
    if _count(bare) < WALK_PIXELS:
        return None
    red, green, blue = ImageChops.difference(a, b).split()
    other = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 255 if v > WALK_MOVED else 0)
    other = ImageChops.lighter(other, ImageChops.invert(_tinted(b, color)))
    return round(_count(ImageChops.darker(bare, other)) / _count(bare), 3)


def _upper_half(points, size):
    """The upper half of the box around an outline (0-1000), as a mask."""
    left, top, right, bottom = area._bbox(points)
    middle = (top + bottom) / 2
    return area.from_polygons([[[left, top], [right, top], [right, middle], [left, middle]]], *size)


def _green(im):
    """The cells of a small RGB image that are plant green."""
    r, g, b = im.split()
    return ImageChops.darker(ImageChops.subtract(g, r).point(lambda v: 255 if v > 0 else 0),
                             ImageChops.subtract(g, b).point(lambda v: 255 if v > 12 else 0))


def emptied(base, before_jpeg, after_jpeg, yard_polygons, next_door=()):
    """What a correction of a drawing took out of its new garden: (the share that looks like the photo again, the share of its green that is
    no longer green). None where there is too little to measure.
    The ground next door doesn't count: taking plants away there is what was asked for."""
    if not yard_polygons:
        return None, None
    a = _small(base)
    before, after = (_small(Image.open(io.BytesIO(x)).convert("RGB").resize(base.size, Image.LANCZOS)) for x in (before_jpeg, after_jpeg))
    lot = area.from_polygons(yard_polygons, a.width, a.height)
    if next_door:
        lot = ImageChops.subtract(lot, area.from_polygons(next_door, a.width, a.height))
    new = ImageChops.darker(lot, _changed(a, before))
    cells = _count(new)
    green = ImageChops.darker(new, _green(before))
    greens = _count(green)
    return (round(_count(ImageChops.subtract(new, _changed(a, after))) / cells, 3) if cells >= EMPTIED_CELLS else None,
            round(_count(ImageChops.subtract(green, _green(after))) / greens, 3) if greens >= GREEN_CELLS else None)


def fidelity(base, design_jpeg, yard_polygons, fit, street=True, kept=(), garage=(), plants=(), walks=(), next_door=(), front_walks=()):
    """Facts about a picture that is already lined up with the photo.

    yard_polygons: outlines (0-1000) of the ground that may change, or None (then only the
    upper half of the photo is compared). kept: [{"label", "points"}] the plants the homeowner
    keeps. garage: outlines of the garage doors; plants: outlines of every plant in the photo, which may hang in
    front of one. walks: outlines of the walks of a side yard, which all stay. front_walks: outlines of the walk to a front door, when no new one was asked for. street: a front yard, where the paving is measured too. edges and covered are None when the
    photo has too little to measure: then the reviewer's own answer stands."""
    facts = {"moved": moved(base, fit), "edges": None, "covered": None, "gone": [], "hidden": [], "half_hidden": [], "part_changed": [], "street": street,
             "old_ground": None, "new_paving": None, "lawn": None, "garage": None, "walk_lost": None, "front_walk": None, "next_door": None, "strip": None}
    if facts["moved"]:
        return facts
    design = Image.open(io.BytesIO(design_jpeg)).convert("RGB")
    if design.size != base.size:
        design = design.resize(base.size, Image.LANCZOS)
    a, b = _small(base), _small(design)
    lot = area.from_polygons(yard_polygons or [], a.width, a.height)
    if yard_polygons:
        fixed = lot.filter(ImageFilter.MaxFilter(2 * YARD_GROW + 1)).point(lambda v: 255 - v)
    else:
        fixed = Image.new("L", a.size, 0)
        fixed.paste(255, (0, 0, a.width, a.height // 2))
    ea, eb = (align._edges(im, a.width).resize(a.size) for im in (base, design))
    if _count(fixed) > 0.05 * a.width * a.height:
        facts["edges"] = round(_agree(ea, eb, fixed), 3)
    changed = _changed(a, b)
    if garage:
        facts["garage"] = _garage(ea, eb, changed, garage, plants)
    if street:
        paved, _ = paving.paving_mask(base)
        # Lawn in a tree's shade can look like concrete. Well inside the lot's outline it isn't.
        paved = ImageChops.subtract(paved, lot.filter(ImageFilter.MinFilter(5)))
        # Shadows, leaves and new edges beside the paving aren't paving that was covered: only patches count.
        inner = ImageChops.darker(paved.filter(ImageFilter.MinFilter(3)), changed).filter(ImageFilter.MinFilter(3))
        if _count(paved) >= PAVING_CELLS:
            facts["covered"] = round(_count(inner) / (a.width * a.height), 4)
        if yard_polygons:
            facts["new_paving"] = _new_paving(b, paving.paving_mask(design)[0], paved, lot, changed)
    covered = ImageChops.subtract(changed, _still_bare(a, b)) if walks or front_walks else changed
    lost = [_walk_lost(covered, area.from_polygons([w], a.width, a.height)) for w in walks]
    facts["walk_lost"] = max((x for x in lost if x is not None), default=None)
    if front_walks:
        facts["front_walk"] = _front_walk(a, covered, area.from_polygons(front_walks, a.width, a.height))
        if facts["front_walk"] is None:
            facts["front_walk"] = _walk_by_driveway(base, design, front_walks, garage)
    if yard_polygons:
        ground = lot.filter(ImageFilter.MinFilter(5))
        if kept:
            ground = ImageChops.subtract(ground, area.from_polygons([p["points"] for p in kept], a.width, a.height))
        facts["old_ground"] = _old_ground(a, b, ground)
        facts["lawn"] = _lawn(b, lot)
        if street:
            facts["strip"] = _strip(base, design, yard_polygons)
    if next_door:
        ground = area.from_polygons(next_door, a.width, a.height).filter(ImageFilter.MinFilter(5))
        facts["next_door"] = round(_count(ImageChops.darker(ground, changed)) / max(1, _count(ground)), 3) if _count(ground) >= NEXT_DOOR_CELLS else None
    for plant in kept or []:
        mask = area.from_polygons([plant["points"]], a.width, a.height)
        cells = _count(mask)
        if cells < GONE_CELLS:
            continue
        other, lines = _count(ImageChops.darker(mask, changed)) / cells, _agree(ea, eb, mask)
        if any(lines < edges and other >= share for edges, share in GONE):
            facts["gone"].append(str(plant["label"])[:60])
            continue
        upper = ImageChops.darker(mask, _upper_half(plant["points"], a.size))
        lower = ImageChops.subtract(mask, upper)
        if _count(lower) >= HIDDEN_CELLS and _agree(ea, eb, lower) < PART_LINES \
                and _count(ImageChops.darker(lower, changed)) / _count(lower) >= PART_CHANGED:
            facts["part_changed"].append(str(plant["label"])[:60])
        cells = _count(upper)
        if cells < HIDDEN_CELLS or _agree(ea, eb, upper) >= HIDDEN_LINES:
            continue
        other = _count(ImageChops.darker(upper, changed)) / cells
        if other >= HALF_HIDDEN:
            facts["hidden" if other >= HIDDEN else "half_hidden"].append(str(plant["label"])[:60])
    return facts
