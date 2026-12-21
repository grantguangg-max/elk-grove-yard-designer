"""Before/after composite images for share previews and Pinterest pins.

  tall(before, after, ...) -> 1000 x 1500 JPEG (2:3, Pinterest's preferred shape)
  wide(before, after, ...) -> 1200 x 630 JPEG (link previews on Facebook, Nextdoor, iMessage)

Both are built on request from the design's own before/after images and are
never stored, so nothing outlives the design (ADR-0013).
The font is the site's Plus Jakarta Sans (SIL Open Font License, fonts/).
"""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

FONT_PATH = Path(__file__).resolve().parent / "fonts" / "PlusJakartaSans.ttf"
GREEN = (27, 107, 67)
INK = (21, 35, 27)
SUN = (242, 193, 78)
WHITE = (255, 255, 255)
SOFT = (220, 235, 224)

_fonts = {}


def font(size, weight="ExtraBold"):
    key = (size, weight)
    if key not in _fonts:
        f = ImageFont.truetype(str(FONT_PATH), size)
        f.set_variation_by_name(weight)
        _fonts[key] = f
    return _fonts[key]


def _open(data):
    return ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")


def _cover(img, w, h):
    """Scale and center-crop to exactly w x h."""
    return ImageOps.fit(img, (w, h), Image.LANCZOS, centering=(0.5, 0.5))


def _tag(draw, xy, text, fill, ink, size=30):
    f = font(size)
    x, y = xy
    l, t, r, b = draw.textbbox((0, 0), text, font=f)
    pad_x, pad_y = int(size * 0.6), int(size * 0.35)
    draw.rounded_rectangle((x, y, x + (r - l) + 2 * pad_x, y + (b - t) + 2 * pad_y),
                           radius=(b - t) // 2 + pad_y, fill=fill)
    draw.text((x + pad_x - l, y + pad_y - t), text, font=f, fill=ink)


def _fit_text(draw, text, max_width, sizes, weight="ExtraBold"):
    """Largest size from `sizes` that fits on one line (last size if none do)."""
    for size in sizes:
        f = font(size, weight)
        if draw.textlength(text, font=f) <= max_width:
            return f
    return font(sizes[-1], weight)


def _jpeg(img):
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86, progressive=True)
    return out.getvalue()


def tall(before, after, title, subtitle="Greater Sacramento · made with YardViz", footer="yardviz.com"):
    W, H, band = 1000, 1500, 170
    half = (H - band) // 2
    canvas = Image.new("RGB", (W, H), GREEN)
    canvas.paste(_cover(_open(before), W, half), (0, band))
    canvas.paste(_cover(_open(after), W, H - band - half), (0, band + half))
    d = ImageDraw.Draw(canvas)
    d.rectangle((0, band + half - 3, W, band + half + 3), fill=WHITE)
    f = _fit_text(d, title, W - 96, [58, 52, 46, 40, 36])
    d.text((48, 36), title, font=f, fill=WHITE)
    d.text((48, 112), subtitle, font=font(28, "SemiBold"), fill=SOFT)
    _tag(d, (32, band + 28), "BEFORE", INK, WHITE)
    _tag(d, (32, band + half + 28), "AFTER", SUN, INK)
    fw = d.textlength(footer, font=font(30))
    _tag(d, (W - 32 - int(fw) - 36, H - 92), footer, WHITE, GREEN)
    return _jpeg(canvas)


def wide(before, after, title, subtitle="Made with YardViz · try it free on your own yard"):
    W, H = 1200, 630
    img_h = 450
    canvas = Image.new("RGB", (W, H), GREEN)
    canvas.paste(_cover(_open(before), W // 2, img_h), (0, 0))
    canvas.paste(_cover(_open(after), W - W // 2, img_h), (W // 2, 0))
    d = ImageDraw.Draw(canvas)
    d.rectangle((W // 2 - 3, 0, W // 2 + 3, img_h), fill=WHITE)
    _tag(d, (24, 24), "BEFORE", INK, WHITE, 26)
    _tag(d, (W // 2 + 24, 24), "AFTER", SUN, INK, 26)
    f = _fit_text(d, title, W - 80, [50, 44, 40, 36, 32])
    d.text((40, img_h + 34), title, font=f, fill=WHITE)
    d.text((40, img_h + 108), subtitle, font=font(28, "SemiBold"), fill=SOFT)
    return _jpeg(canvas)
