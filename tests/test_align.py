"""align.py: the design must line up with the photo, pixel for pixel."""
import io
import random

from PIL import Image, ImageChops, ImageDraw, ImageStat

import align


def house(width=1600, height=1200, planting=False, seed=1):
    image = Image.new("RGB", (width, height), (150, 190, 230))
    d = ImageDraw.Draw(image)
    sx, sy = width / 1600, height / 1200
    d.polygon([(300 * sx, 500 * sy), (800 * sx, 220 * sy), (1300 * sx, 500 * sy)], fill=(90, 60, 50))
    d.rectangle((350 * sx, 500 * sy, 1250 * sx, 900 * sy), fill=(220, 210, 190))
    for x in (420, 640, 1000):
        d.rectangle((x * sx, 580 * sy, (x + 140) * sx, 720 * sy), fill=(60, 80, 100))
    d.rectangle((0, 900 * sy, width, height), fill=(170, 150, 90))
    if planting:
        rnd = random.Random(seed)
        for _ in range(80):
            x, y, r = rnd.randint(0, width), rnd.randint(int(900 * sy), int(1110 * sy)), rnd.randint(15, 50)
            d.ellipse((x - r, y - r, x + r, y + r), fill=(rnd.randint(40, 120), rnd.randint(100, 170), 50))
    return image


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def jpeg(image):
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def house_error(a, b):
    box = (300, 200, 1300, 900)
    return ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box)).convert("L")).mean[0]


def test_prepare_base_limits_size_and_keeps_shape():
    base, data = align.prepare_base(jpeg(house(4032, 3024)))
    assert base.size == (1600, 1200)
    assert Image.open(io.BytesIO(data)).size == (1600, 1200)
    small, _ = align.prepare_base(jpeg(house(800, 600)))
    assert small.size == (800, 600)  # never enlarged


def test_different_size_and_shape_is_fitted_exactly():
    base = house()
    wide = house(1344, 768, planting=True)  # 16:9 answer for a 4:3 photo
    out, info = align.match_to(base, png(wide))
    assert Image.open(io.BytesIO(out)).size == base.size
    assert info["cropped"] is True and info["gemini_size"] == [1344, 768]


def test_drift_is_undone():
    base = house()
    after = house(planting=True)
    for scale, dx, dy in [(1.03, -20, 12), (0.97, 30, -25)]:
        drifted = align._warp(after, scale, dx, dy, Image.BICUBIC).resize((1184, 888))
        naive = drifted.resize(base.size)
        out, info = align.match_to(base, png(drifted))
        fixed = Image.open(io.BytesIO(out)).convert("RGB")
        assert info["scale"] != 1.0
        assert house_error(base, fixed) < 3 < house_error(base, naive)


def test_a_clean_result_is_left_alone():
    base = house()
    out, info = align.match_to(base, png(house(planting=True)))
    assert (info["scale"], info["dx"], info["dy"]) == (1.0, 0.0, 0.0)
