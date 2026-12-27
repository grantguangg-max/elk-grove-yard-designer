"""Find the photo's own paving (ADR-0030; since v26 it is only measured, ADR-0032).

Gemini sometimes narrows the sidewalk, plants over the driveway or takes out a short walk.
compose.fidelity() uses this mask to see whether that happened:

- paving is smooth, low-saturation ground (concrete, asphalt) that is connected to large paving
  at the bottom of the photo (the street, the sidewalk, the driveway)
- walls are left out by a ceiling just above the highest paving
- gravel and river rock are too textured; boulders and other small gray things don't touch the
  street and aren't large enough to count on their own

Pillow only (the Lambda layer has no numpy); the photo is worked on at a quarter of its size, so
this takes about a second.
"""
from collections import deque

from PIL import Image, ImageChops, ImageFilter, ImageStat

Q = 4                  # work at a quarter of the photo's width and height
SAT_SEED = 34          # HSV saturation (0-255) for sure paving: concrete and asphalt are near gray
SAT_GROW = 40          # a little warmer, for sunlit concrete and curbs next to sure paving
V_LO, V_HI = 60, 252   # not deep shadow, not blown-out highlight
SHADE_V = 80           # v24.6: concrete in a tree's shade turns dark and bluish, so its saturation is high;
SHADE_CHROMA = 40      # it counts when its color spread is small, it leans blue (b - r >= SHADE_BLUE)
SHADE_BLUE = 8         # and it isn't green (g - b <= 5), unlike grass in the same shade
YELLOW = 30            # v24.6: dry lawn is pale and nearly gray too, but yellow: min(r, g) - b is 40+
DARK = 100             # v24.6: below this brightness, shaded lawn and bark look gray as well; dark paving
                       # (asphalt, concrete in shade) is neutral or bluish (b >= r), they are warm
T_SEED = 30            # texture (median local contrast) for sure paving; phone photos show concrete grain
T_GROW = 55            # gravel, river rock and boulders sit well above this (60-100)
SEED_TOP = 0.55        # sure paving is looked for in the bottom 45% of the photo only
CEIL_PCT = 0.005       # the ceiling sits at the top of the sure paving (ignoring the top 0.5%)...
CEIL_MARGIN = 6        # ...plus 6 rows (24 px), to take in a walk along the house
H_JUMP = 7             # growing may jump a gap up to 7 columns wide (a tree trunk across a walk)
BOTTOM = 0.08          # sure paving must touch the bottom 8% of the photo (the street)...
MIN_AREA = 0.006       # ...or be large on its own (a sidewalk band when no street shows)...
BAND_WIDTH = 0.35      # ...or span at least 35% of the photo's width (a sidewalk or driveway edge)
V_JUMP = 3             # rows growing may jump up or down (the line between a curb and the street)


def _mask(size, data):
    return Image.frombytes("L", size, bytes(data))


def _texture(value_full, size):
    """Median of the 3x3 local contrast in each 4x4 cell: low on concrete (an edge
    crossing a cell doesn't move the median), high on gravel, rock and plants."""
    contrast = ImageChops.subtract(value_full.filter(ImageFilter.MaxFilter(3)),
                                   value_full.filter(ImageFilter.MinFilter(3)))
    w, h = size
    full_w = contrast.width
    raw = contrast.tobytes()
    out = bytearray(w * h)
    for y in range(h):
        rows = [raw[(Q * y + dy) * full_w:(Q * y + dy + 1) * full_w] for dy in range(Q)]
        for x in range(w):
            a = Q * x
            cell = sorted(rows[0][a:a + Q] + rows[1][a:a + Q] + rows[2][a:a + Q] + rows[3][a:a + Q])
            out[y * w + x] = (cell[7] + cell[8]) >> 1
    return out


def _main_seeds(seed, w, h):
    """Keep sure-paving pieces that touch the bottom of the photo or are large."""
    keep = bytearray(w * h)
    seen = bytearray(w * h)
    bottom_row = h * (1 - BOTTOM)
    min_area = MIN_AREA * w * h
    for start in range(w * h):
        if not seed[start] or seen[start]:
            continue
        seen[start] = 1
        stack, comp, touches = [start], [], False
        while stack:
            j = stack.pop()
            comp.append(j)
            y, x = divmod(j, w)
            if y >= bottom_row:
                touches = True
            for dy in (-1, 0, 1):
                yy = y + dy
                if 0 <= yy < h:
                    for dx in (-1, 0, 1):
                        xx = x + dx
                        if 0 <= xx < w:
                            k = yy * w + xx
                            if seed[k] and not seen[k]:
                                seen[k] = 1
                                stack.append(k)
        xs = [j % w for j in comp]
        if touches or len(comp) >= min_area or max(xs) - min(xs) >= BAND_WIDTH * w:
            for j in comp:
                keep[j] = 255
    return keep


def _grow(seed, loose, w, h):
    """Flood from the sure paving through likely paving: 8 neighbours, plus jumps
    of up to H_JUMP columns sideways and two rows up or down."""
    out = bytearray(seed)
    queue = deque(i for i in range(w * h) if seed[i])
    while queue:
        j = queue.popleft()
        y, x = divmod(j, w)
        for dy in (-V_JUMP, V_JUMP):  # over a thin edge, such as the line between a curb and the street
            yy = y + dy
            if 0 <= yy < h:
                k = yy * w + x
                if loose[k] and not out[k]:
                    out[k] = 255
                    queue.append(k)
        for dy in (-1, 0, 1):
            yy = y + dy
            if not 0 <= yy < h:
                continue
            span = range(-H_JUMP, H_JUMP + 1) if dy == 0 else (-1, 0, 1)
            for dx in span:
                xx = x + dx
                if 0 <= xx < w:
                    k = yy * w + xx
                    if loose[k] and not out[k]:
                        out[k] = 255
                        queue.append(k)
    return out


CAST = 24              # v25.2: a street this far from gray means the whole photo has a colour cast
CAST_ROWS = 0.06       # the bottom 6% of a front-yard photo is nearly always the street


def without_cast(small, texture):
    """A real phone photo (hazy lens, open shade) can be so blue that no concrete looks gray and no
    paving is found at all. The street is asphalt, so its colour is the cast: take that off, for
    finding the paving only. Blue casts only; a warm or green bottom edge may be earth or grass."""
    w, h = small.size
    rows = max(2, round(h * CAST_ROWS))
    band = small.crop((0, h - rows, w, h))
    if sorted(texture[(h - rows) * w:])[rows * w // 2] >= T_SEED:
        return small
    r, g, b = ImageStat.Stat(band).median
    if not (r < g < b) or b - r < CAST:
        return small
    shift = [g - r, 0, g - b]
    return small.point([min(255, max(0, v + d)) for d in shift for v in range(256)])


def paving_mask(base):
    """The original photo's paving, as an L mask at a quarter of its size."""
    w, h = base.width // Q, base.height // Q
    small = base.crop((0, 0, w * Q, h * Q)).reduce(Q)
    value_full = base.crop((0, 0, w * Q, h * Q)).convert("HSV").split()[2]
    t = _texture(value_full, (w, h))
    small = without_cast(small, t)
    _, sat, val = small.convert("HSV").split()
    s, v = sat.tobytes(), val.tobytes()
    rgb = small.tobytes()
    n = w * h
    gray = bytearray(n)   # 2: near gray, 1: a little warmer, 0: not paving
    for i in range(n):
        r, g, b = rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2]
        if not V_LO <= v[i] <= V_HI:
            continue
        if v[i] >= SHADE_V and max(r, g, b) - min(r, g, b) < SHADE_CHROMA and b - r >= SHADE_BLUE and g - b <= 5:
            gray[i] = 2   # concrete in shade
        elif min(r, g) - b >= YELLOW:
            continue      # dry lawn, sand, bark
        elif v[i] < DARK and b < r:
            continue      # lawn, mulch or a trunk in shade
        elif s[i] < SAT_SEED:
            gray[i] = 2
        elif s[i] < SAT_GROW:
            gray[i] = 1
    seed = bytearray(255 if gray[i] == 2 and t[i] < T_SEED else 0 for i in range(n))
    loose = bytearray(255 if gray[i] and t[i] < T_GROW else 0 for i in range(n))
    seed_img = _mask((w, h), seed).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    seed = bytearray(seed_img.tobytes())
    top = int(h * SEED_TOP)
    seed[:top * w] = bytes(top * w)
    # v24.6: pieces of sure paving cut apart by cracks, joints or JPEG blocks join the main pieces
    # when they're within a jump of them (a driveway cut off from the sidewalk by its apron's joint).
    seed = _grow(_main_seeds(seed, w, h), seed, w, h)
    total = sum(1 for b in seed if b)
    if not total:
        return _mask((w, h), bytes(n)), 0
    acc, ceiling = 0, h
    for y in range(h):
        acc += sum(1 for b in seed[y * w:(y + 1) * w] if b)
        if acc > total * CEIL_PCT:
            ceiling = max(0, y - CEIL_MARGIN)
            break
    loose[:ceiling * w] = bytes(ceiling * w)
    grown = _grow(seed, loose, w, h)
    closed = _mask((w, h), grown).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    closed = bytearray(closed.tobytes())
    closed[:ceiling * w] = bytes(ceiling * w)
    return _mask((w, h), closed), ceiling
