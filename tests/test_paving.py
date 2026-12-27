"""The photo's own paving is found (ADR-0030); since v26 it is only measured, never pasted (ADR-0032)."""
import io
import random

from PIL import Image, ImageDraw

import paving

W, H = 736, 544


def _noise(draw, box, base, spread, seed, step=2):
    rnd = random.Random(seed)
    x0, y0, x1, y1 = box
    for y in range(y0, y1, step):
        for x in range(x0, x1, step):
            c = tuple(max(0, min(255, base[i] + rnd.randint(-spread, spread))) for i in range(3))
            draw.rectangle((x, y, x + step - 1, y + step - 1), fill=c)


def scene():
    """A front yard from the street: sky, a tan stucco house with a pale garage door, a lawn,
    a gravel strip and a gray boulder by the sidewalk, the sidewalk, a grass strip, the curb
    and the street."""
    img = Image.new("RGB", (W, H), (120, 170, 230))
    d = ImageDraw.Draw(img)
    d.rectangle((60, 120, 680, 300), fill=(196, 178, 146))           # stucco house
    d.rectangle((460, 200, 640, 300), fill=(214, 206, 188))          # garage door
    _noise(d, (0, 300, W, 400), (90, 140, 60), 30, 1)                 # lawn
    rnd = random.Random(2)                                            # gray gravel strip: fine,
    for y in range(370, 400):                                         # high-contrast grain
        for x in range(40, 200):
            g = max(0, min(255, 150 + rnd.randint(-60, 60)))
            d.point((x, y), fill=(g, g, g - 2))
    d.ellipse((260, 330, 300, 362), fill=(150, 150, 152))             # a gray boulder in the lawn
    d.rectangle((0, 400, W, 430), fill=(200, 200, 196))               # sidewalk
    _noise(d, (0, 430, W, 470), (120, 150, 70), 30, 3)                 # grass strip
    d.rectangle((0, 470, W, 482), fill=(210, 210, 206))               # curb
    d.rectangle((0, 482, W, H), fill=(100, 100, 104))                 # street
    d.rectangle((500, 300, 640, 400), fill=(205, 203, 198))           # driveway
    return img


def jpeg(img):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def pixel(img_bytes, xy):
    return Image.open(io.BytesIO(img_bytes)).convert("RGB").getpixel(xy)


def close(a, b, tol=18):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_the_paving_mask_skips_walls_gravel_and_boulders():
    mask, ceiling = paving.paving_mask(scene())
    m = mask.load()
    q = paving.Q
    assert m[300 // q, 415 // q] and m[300 // q, 476 // q] and m[300 // q, 510 // q]   # sidewalk, curb, street
    assert m[560 // q, 350 // q]                                                    # driveway
    assert not m[120 // q, 385 // q] and not m[280 // q, 346 // q]                  # gravel, boulder
    assert not m[550 // q, 250 // q] and not m[150 // q, 200 // q]                  # garage door, wall
    assert ceiling * q > 250


def test_real_photo_finds_the_street_sidewalk_driveway_and_the_walk():
    """The sample home's photo (tests/fixtures): the same numbers the browser prototype gave."""
    from pathlib import Path
    photo = Path(__file__).parent / "fixtures" / "sample-home.jpg"
    base = Image.open(photo).convert("RGB")
    mask, ceiling = paving.paving_mask(base)
    w, h = mask.size
    data = mask.tobytes()
    share = sum(1 for b in data if b) / (w * h)
    assert 0.30 < share < 0.37
    walk = sum(1 for y in range(147, 155) for x in range(150, 219) if data[y * w + x])
    assert walk > 80                       # the short walk from the driveway to the door
    assert 140 <= ceiling <= 152           # nothing above the house's base
    assert not any(data[y * w + x] for y in range(60, 135) for x in range(200, 255))  # garage door


def _mask_of(name):
    from pathlib import Path
    base = Image.open(Path(__file__).parent / "fixtures" / name).convert("RGB")
    mask, ceiling = paving.paving_mask(base)
    w, data = mask.width, mask.tobytes()

    def share(x0, y0, x1, y1):
        cells = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
        return sum(1 for x, y in cells if data[y * w + x]) / len(cells)
    return share, ceiling


def test_a_sidewalk_in_tree_shade_is_paving_and_the_shaded_lawn_is_not():
    """v24.6: the Craftsman's sidewalk lies in a street tree's dappled shade (dark and bluish)."""
    share, _ = _mask_of("craftsman-shade.jpg")
    assert share(75, 207, 143, 213) > 0.95                      # shaded sidewalk
    assert share(160, 180, 185, 205) > 0.9                      # walk to the porch steps
    assert share(209, 179, 299, 200) < 0.01                     # lawn (one edge cell)
    assert share(30, 140, 50, 200) == 0                         # the tree's trunk
    assert share(87, 145, 99, 170) == 0 and share(264, 145, 279, 170) == 0   # brick piers


def test_a_phone_photo_of_a_ranch_finds_its_driveway_but_not_the_shaded_lawn():
    """v24.6: concrete grain and JPEG blocks no longer hide the driveway; lawn under the tree,
    nearly gray in shade but warm, stays out."""
    share, _ = _mask_of("ranch-tree-shade.jpg")
    assert share(20, 190, 340, 195) > 0.95 and share(20, 215, 340, 260) > 0.95   # sidewalk, street
    assert share(250, 162, 320, 185) > 0.6                                       # driveway
    assert share(15, 165, 160, 185) == 0                                         # lawn in the tree's shade
    assert share(280, 125, 340, 150) == 0                                        # garage door


def test_the_alignment_border_is_the_designs_own_edge():
    """v25.3: a shifted design uncovers one side. No join shows there, and no strip of the photo."""
    import align
    sky_photo = Image.new("RGB", (W, H), (110, 160, 230))
    ImageDraw.Draw(sky_photo).rectangle((200, 250, 540, 450), fill=(190, 170, 140))
    design = Image.new("RGB", (W, H), (140, 185, 245))            # a paler sky, as Gemini draws it
    ImageDraw.Draw(design).rectangle((200, 210, 540, 410), fill=(190, 170, 140))
    out, info = align.match_to(sky_photo, jpeg(design))
    assert info["dy"] > 20
    img = Image.open(io.BytesIO(out)).convert("RGB")
    assert all(close(img.getpixel((60, y)), (140, 185, 245), 4) for y in range(0, 120, 3))
