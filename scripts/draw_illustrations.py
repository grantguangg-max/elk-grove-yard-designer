#!/usr/bin/env python3
"""Draws the home page's fallback before/after illustrations (one yard, five versions).

Used until real examples exist (scripts/try_designs.py --save-example). Run: python scripts/draw_illustrations.py

Every file shares the same 1600x900 frame and house, so they line up exactly in
the slider. Output: web/examples/illustration-*.svg
"""
import math
import random
import sys
from pathlib import Path

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "web" / "examples"
W, H = 1600, 900

LIFT = 110  # the house is drawn this much higher, leaving more of the frame for the yard


def Y(y):
    """Ground positions: the 640-830 band of the original sketch spread over 530-805."""
    return 530 + (y - 640) * 1.45


def P(poly):
    return [(x, Y(y)) for x, y in poly]


YARD = P([(0, 640), (906, 640), (851, 830), (0, 830)])  # left of the driveway


def inside(poly, x, y):
    hit = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def pts(poly):
    return " ".join(f"{x:.0f},{y:.0f}" for x, y in poly)


def house():
    s = []
    s.append('<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
             '<stop offset="0" stop-color="#BFDDF2"/><stop offset="1" stop-color="#EAF4F7"/></linearGradient>'
             '<linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#EFE6D3"/>'
             '<stop offset="1" stop-color="#E2D6BF"/></linearGradient></defs>')
    s.append(f'<rect width="{W}" height="{H}" fill="url(#sky)"/>')
    s.append(f'<g transform="translate(0,-{LIFT})">')
    # Distant trees behind the house
    for cx, cy, r, c in [(150, 420, 120, "#9DB88A"), (330, 380, 90, "#8FAE7C"), (1380, 400, 130, "#9DB88A"),
                         (1530, 430, 110, "#8FAE7C"), (1190, 330, 80, "#A9C296"), (520, 340, 70, "#A9C296")]:
        s.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{c}"/>')
    # Wall, roof, fascia
    s.append('<rect x="330" y="380" width="940" height="262" fill="url(#wall)"/>')
    s.append('<polygon points="280,392 490,272 1110,272 1320,392" fill="#7A6355"/>')
    s.append('<polygon points="280,392 1320,392 1320,404 280,404" fill="#5E4A3F"/>')
    for y in range(296, 392, 16):  # roof tile rows
        s.append(f'<line x1="{490 - (y - 272) * 1.75:.0f}" y1="{y}" x2="{1110 + (y - 272) * 1.75:.0f}" y2="{y}" stroke="#6D5749" stroke-width="2" opacity="0.45"/>')
    s.append('<rect x="330" y="404" width="940" height="10" fill="#000" opacity="0.08"/>')
    # Windows
    for x, y, w, h in [(390, 465, 180, 100), (760, 470, 110, 85)]:
        s.append(f'<rect x="{x - 8}" y="{y - 8}" width="{w + 16}" height="{h + 16}" fill="#FFFFFF"/>')
        s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#7393AA"/>')
        s.append(f'<polygon points="{x},{y} {x + w * 0.55},{y} {x},{y + h * 0.7}" fill="#A9C2D3" opacity="0.6"/>')
        s.append(f'<line x1="{x + w / 2}" y1="{y}" x2="{x + w / 2}" y2="{y + h}" stroke="#FFFFFF" stroke-width="6"/>')
    # Front door with porch step
    s.append('<rect x="640" y="492" width="86" height="150" fill="#FFFFFF"/>')
    s.append('<rect x="648" y="500" width="70" height="142" fill="#5B4636"/>')
    s.append('<circle cx="706" cy="575" r="4" fill="#E2C38A"/>')
    s.append('<rect x="620" y="636" width="126" height="10" fill="#CFC9BD"/>')
    # Garage
    s.append('<rect x="905" y="462" width="320" height="180" fill="#FFFFFF"/>')
    s.append('<rect x="917" y="474" width="296" height="168" fill="#F1ECE2"/>')
    for y in range(500, 640, 34):
        s.append(f'<line x1="917" y1="{y}" x2="1213" y2="{y}" stroke="#D8D0C2" stroke-width="3"/>')
    # Wall lights
    for x in (620, 892, 1240):
        s.append(f'<rect x="{x}" y="505" width="12" height="22" rx="3" fill="#3B3A36"/>')
    s.append('</g>')
    return s


def ground():
    s = []
    top, walk_y, curb_y, street_y = Y(640), Y(830), Y(830) + 40, Y(830) + 54
    s.append(f'<polygon points="{pts(P([(905, 642), (1225, 642), (1420, 830), (850, 830)]))}" fill="#CBC7BF"/>')
    s.append(f'<polygon points="{pts([(1225, top), (W, top), (W, walk_y), (1420, walk_y)])}" fill="#ABA567"/>')
    s.append(f'<rect x="0" y="{walk_y:.0f}" width="{W}" height="40" fill="#DAD6CD"/>')
    for x in range(0, W, 120):
        s.append(f'<line x1="{x}" y1="{walk_y:.0f}" x2="{x - 8}" y2="{curb_y:.0f}" stroke="#C6C1B6" stroke-width="2"/>')
    s.append(f'<rect x="0" y="{curb_y:.0f}" width="{W}" height="14" fill="#B6B1A7"/>')
    s.append(f'<rect x="0" y="{street_y:.0f}" width="{W}" height="{H - street_y:.0f}" fill="#7F7F7C"/>')
    return s


def plant_mound(x, y, r, colour, dot=None, rng=None, dots=0):
    s = [f'<ellipse cx="{x:.0f}" cy="{y + r * 0.25:.0f}" rx="{r * 1.05:.0f}" ry="{r * 0.35:.0f}" fill="#000" opacity="0.12"/>',
         f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{r:.0f}" ry="{r * 0.8:.0f}" fill="{colour}"/>',
         f'<ellipse cx="{x - r * 0.3:.0f}" cy="{y - r * 0.3:.0f}" rx="{r * 0.45:.0f}" ry="{r * 0.3:.0f}" fill="#FFFFFF" opacity="0.14"/>']
    for _ in range(dots):
        a, d = rng.uniform(0, 2 * math.pi), rng.uniform(0, r * 0.85)
        s.append(f'<circle cx="{x + math.cos(a) * d:.0f}" cy="{y + math.sin(a) * d * 0.75:.0f}" r="{max(2.5, r * 0.09):.1f}" fill="{dot}"/>')
    return s


def grass_clump(x, y, h, colour):
    s = [f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{h * 0.45:.0f}" ry="{h * 0.12:.0f}" fill="#000" opacity="0.12"/>']
    for i in range(-6, 7):
        tip_x = x + i * h * 0.09
        s.append(f'<path d="M{x:.0f},{y:.0f} Q{x + i * h * 0.03:.0f},{y - h * 0.6:.0f} {tip_x:.0f},{y - h + abs(i) * h * 0.06:.0f}" '
                 f'stroke="{colour}" stroke-width="3" fill="none" stroke-linecap="round"/>')
    return s


def spikes(x, y, h, colour, flower):
    s = [f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{h * 0.45:.0f}" ry="{h * 0.25:.0f}" fill="{colour}"/>']
    for i in range(-3, 4):
        tx = x + i * h * 0.12
        s.append(f'<line x1="{tx:.0f}" y1="{y - h * 0.1:.0f}" x2="{tx + i * 2:.0f}" y2="{y - h:.0f}" stroke="{flower}" stroke-width="6" stroke-linecap="round"/>')
    return s


def agave(x, y, r, colour):
    s = [f'<ellipse cx="{x:.0f}" cy="{y + 4:.0f}" rx="{r:.0f}" ry="{r * 0.3:.0f}" fill="#000" opacity="0.15"/>']
    for k in range(9):
        a = math.pi + k * math.pi / 8
        tx, ty = x + math.cos(a) * r, y + math.sin(a) * r * 0.9
        side = 0.14 * r
        nx, ny = -math.sin(a) * side, math.cos(a) * side
        s.append(f'<polygon points="{x + nx:.0f},{y + ny:.0f} {tx:.0f},{ty:.0f} {x - nx:.0f},{y - ny:.0f}" fill="{colour}"/>')
    return s


def boulder(x, y, r):
    return [f'<ellipse cx="{x:.0f}" cy="{y + r * 0.35:.0f}" rx="{r * 1.1:.0f}" ry="{r * 0.3:.0f}" fill="#000" opacity="0.15"/>',
            f'<path d="M{x - r:.0f},{y + r * 0.35:.0f} Q{x - r * 0.9:.0f},{y - r * 0.6:.0f} {x - r * 0.1:.0f},{y - r * 0.7:.0f} '
            f'Q{x + r * 0.9:.0f},{y - r * 0.6:.0f} {x + r:.0f},{y + r * 0.35:.0f} Z" fill="#A29D93"/>',
            f'<path d="M{x - r * 0.6:.0f},{y - r * 0.2:.0f} Q{x - r * 0.2:.0f},{y - r * 0.6:.0f} {x + r * 0.3:.0f},{y - r * 0.5:.0f}" '
            f'stroke="#C3BEB4" stroke-width="5" fill="none" stroke-linecap="round"/>']


def tree(x, y, size, canopy="#4F7F3F"):
    return [f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{size * 0.9:.0f}" ry="{size * 0.2:.0f}" fill="#000" opacity="0.14"/>',
            f'<path d="M{x - 10:.0f},{y:.0f} L{x - 6:.0f},{y - size * 1.3:.0f} L{x + 6:.0f},{y - size * 1.3:.0f} L{x + 10:.0f},{y:.0f} Z" fill="#6A4E3A"/>',
            f'<circle cx="{x - size * 0.45:.0f}" cy="{y - size * 1.55:.0f}" r="{size * 0.6:.0f}" fill="{canopy}"/>',
            f'<circle cx="{x + size * 0.45:.0f}" cy="{y - size * 1.5:.0f}" r="{size * 0.62:.0f}" fill="{canopy}"/>',
            f'<circle cx="{x:.0f}" cy="{y - size * 1.95:.0f}" r="{size * 0.66:.0f}" fill="{canopy}"/>',
            f'<circle cx="{x - size * 0.25:.0f}" cy="{y - size * 2.1:.0f}" r="{size * 0.3:.0f}" fill="#FFFFFF" opacity="0.12"/>']


def scatter(rng, n, poly, avoid=(), margin=0, ymin=650, ymax=820):
    out = []
    tries = 0
    while len(out) < n and tries < n * 200:
        tries += 1
        x, y = rng.uniform(10, 870), Y(rng.uniform(ymin, ymax))
        if not inside(poly, x, y) or any(inside(a, x, y) for a in avoid):
            continue
        if any((x - a) ** 2 + (y - b) ** 2 < margin ** 2 for a, b in out):
            continue
        out.append((x, y))
    return sorted(out, key=lambda p: p[1])  # back to front


WALK = P([(648, 646), (720, 646), (650, 830), (560, 830)])  # door to sidewalk


def depth(y):
    """Things nearer the street are drawn a little bigger."""
    return 0.85 + 0.45 * (y - Y(640)) / (Y(830) - Y(640))


def before():
    rng = random.Random(4)
    s = [f'<polygon points="{pts(YARD)}" fill="#BDB06C"/>']
    for _ in range(30):
        x, y = rng.uniform(20, 860), Y(rng.uniform(655, 825))
        s.append(f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{rng.uniform(30, 95) * depth(y):.0f}" ry="{rng.uniform(9, 24) * depth(y):.0f}" fill="#A9915C" opacity="0.8"/>')
    for _ in range(90):
        x, y = rng.uniform(10, 860), Y(rng.uniform(650, 828))
        s.append(f'<line x1="{x:.0f}" y1="{y:.0f}" x2="{x + rng.uniform(-4, 4):.0f}" y2="{y - 11:.0f}" stroke="#8F8A4E" stroke-width="2"/>')
    s.append(f'<polygon points="{pts(WALK)}" fill="#D3CEC4"/>')
    for x in (370, 470, 560):  # tired foundation shrubs
        s.append(f'<rect x="{x}" y="{Y(640) - 34:.0f}" width="70" height="44" rx="10" fill="#7E8A5A"/>')
    return s


def native():
    rng = random.Random(7)
    path = P([(648, 646), (720, 646), (700, 700), (640, 760), (655, 830), (530, 830), (560, 750), (620, 690)])
    bed1 = P([(0, 668), (300, 648), (600, 662), (615, 700), (300, 690), (0, 720)])
    bed2 = P([(0, 760), (250, 738), (520, 770), (515, 830), (0, 830)])
    s = [f'<polygon points="{pts(YARD)}" fill="#D9C49C"/>',
         f'<polygon points="{pts(bed1)}" fill="#7A5B40"/>', f'<polygon points="{pts(bed2)}" fill="#7A5B40"/>',
         f'<polygon points="{pts(path)}" fill="#E9DABA"/>']
    for x, y, r in [(220, 735, 34), (470, 748, 26), (800, 720, 42), (120, 805, 24)]:
        s += boulder(x, Y(y), r * depth(Y(y)))
    for x, y in scatter(rng, 26, YARD, avoid=[path], margin=50):
        k, d = rng.random(), depth(y)
        if k < 0.3:
            s += plant_mound(x, y, rng.uniform(28, 42) * d, "#4D6B3A", "#8B3A2A", rng, 3)      # manzanita
        elif k < 0.5:
            s += grass_clump(x, y, rng.uniform(44, 64) * d, "#B9AF72")                         # deer grass
        elif k < 0.7:
            s += plant_mound(x, y, rng.uniform(22, 32) * d, "#A9B79D", "#C8D3BE", rng, 4)      # sage
        elif k < 0.85:
            s += plant_mound(x, y, rng.uniform(24, 34) * d, "#5C7A45", "#5E74C6", rng, 12)     # ceanothus
        else:
            s += plant_mound(x, y, rng.uniform(16, 22) * d, "#7F9A55", "#F28C28", rng, 9)      # poppies
    return s


def modern():
    rng = random.Random(11)
    s = [f'<polygon points="{pts(YARD)}" fill="#6C6964"/>']
    for _ in range(700):
        x, y = rng.uniform(0, 870), rng.uniform(Y(642), Y(828))
        if inside(YARD, x, y):
            s.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="1.7" fill="#8A8681"/>')
    band_top, band_bottom = Y(700), Y(770)
    s.append(f'<rect x="0" y="{band_top:.0f}" width="555" height="{band_bottom - band_top:.0f}" fill="#57544F"/>')
    s.append(f'<line x1="0" y1="{band_top:.0f}" x2="555" y2="{band_top:.0f}" stroke="#2F2F2D" stroke-width="4"/>')
    s.append(f'<line x1="0" y1="{band_bottom:.0f}" x2="555" y2="{band_bottom:.0f}" stroke="#2F2F2D" stroke-width="4"/>')
    for i, y in enumerate([646, 690, 734, 778]):
        x, w, h = 650 - i * 22, 150 + i * 16, 34 + i * 4
        top = Y(y)
        poly = [(x - 10, top), (x + w - 70, top), (x + w - 78, top + h), (x - 20, top + h)]
        s.append(f'<polygon points="{pts(poly)}" fill="#DCD8D0"/>')
        s.append(f'<polyline points="{pts(poly[1:3] + poly[3:])}" stroke="#B5B0A6" stroke-width="2" fill="none"/>')
    for x in range(40, 540, 95):
        s += agave(x, (band_top + band_bottom) / 2 + 10, 38, "#6F9A86")
    for x in range(20, 520, 46):
        s += plant_mound(x + 20, Y(812), 17, "#8FA9AB")
    for x, y in [(120, 668), (330, 668), (520, 668), (790, 790), (845, 700)]:
        s += grass_clump(x, Y(y), 74 * depth(Y(y)), "#CDBE8E")
    s += tree(790, Y(720), 56, "#6E8C5B")
    return s


def spikes(x, y, h, colour, flower):
    s = [f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{h * 0.42:.0f}" ry="{h * 0.2:.0f}" fill="{colour}"/>']
    for i in range(-3, 4):
        tx = x + i * h * 0.11
        top = y - h * (0.85 + 0.15 * math.cos(i))
        s.append(f'<line x1="{tx:.0f}" y1="{y - h * 0.08:.0f}" x2="{tx + i * 1.5:.0f}" y2="{top:.0f}" stroke="#5E7B45" stroke-width="2"/>')
        for k in range(5):
            fy = top + k * h * 0.09
            s.append(f'<circle cx="{tx + i * 1.5 * (1 - k / 5):.0f}" cy="{fy:.0f}" r="{2.8 - k * 0.2:.1f}" fill="{flower}"/>')
    return s


def pollinator():
    rng = random.Random(19)
    s = [f'<polygon points="{pts(YARD)}" fill="#7A5B40"/>']
    stones = []
    for i in range(10):
        t = i / 9
        x = 682 - 200 * math.sin(t * math.pi * 0.9)
        y = Y(650 + 178 * t)
        stones.append((x, y, (22 + 10 * t)))
    for x, y, r in stones:
        s.append(f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="{r * 1.5:.0f}" ry="{r * 0.55:.0f}" fill="#CFC2A9"/>')
        s.append(f'<ellipse cx="{x - r * 0.3:.0f}" cy="{y - r * 0.12:.0f}" rx="{r * 0.6:.0f}" ry="{r * 0.18:.0f}" fill="#E0D6C2"/>')
    for x, y in scatter(rng, 90, YARD, margin=27):
        if any((x - a) ** 2 + ((y - b) * 2.2) ** 2 < (r * 1.9) ** 2 for a, b, r in stones):
            continue
        k, d = rng.random(), depth(y)
        if k < 0.35:
            s += plant_mound(x, y, rng.uniform(21, 30) * d, "#7E8F6A", "#8E7CC3", rng, 16)    # lavender
        elif k < 0.55:
            s += spikes(x, y, rng.uniform(40, 54) * d, "#5E7B45", "#9B4BC0")                  # salvia
        elif k < 0.75:
            s += plant_mound(x, y, rng.uniform(17, 25) * d, "#6F8F4E", "#EBCB3E", rng, 10)    # yarrow
        else:
            s += plant_mound(x, y, rng.uniform(19, 27) * d, "#5F8248", "#DA7FA0", rng, 9)     # coneflower
    return s


def family():
    rng = random.Random(23)
    lawn = (f"M70,{Y(700):.0f} Q300,{Y(652):.0f} 560,{Y(690):.0f} Q650,{Y(740):.0f} 560,{Y(792):.0f} "
            f"Q300,{Y(818):.0f} 90,{Y(792):.0f} Q15,{Y(745):.0f} 70,{Y(700):.0f} Z")
    s = [f'<polygon points="{pts(YARD)}" fill="#7A5B40"/>',
         f'<path d="{lawn}" fill="#7DB65A" stroke="#5E5A54" stroke-width="4"/>']
    for _ in range(120):
        x, y = rng.uniform(80, 560), rng.uniform(Y(690), Y(790))
        s.append(f'<path d="M{x:.0f},{y:.0f} l2,-8" stroke="#6AA24A" stroke-width="2"/>')
    for x, y in [(690, 668), (682, 712), (668, 756), (650, 800)]:
        s.append(f'<ellipse cx="{x}" cy="{Y(y):.0f}" rx="{34 * depth(Y(y)):.0f}" ry="{13 * depth(Y(y)):.0f}" fill="#D2CABB"/>')
    for x in range(20, 620, 58):
        s += plant_mound(x, Y(652), 22, "#4F7F3F", "#E6C9A8", rng, 3)
    for x, y in [(775, 700), (825, 760), (760, 810)]:
        s += plant_mound(x, Y(y), 32 * depth(Y(y)), "#5B8A46")
    s += tree(170, Y(805), 74)
    return s


def svg(layers):
    body = "\n".join(house() + ground() + layers)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">\n'
            f'{body}\n</svg>\n')


OUT.mkdir(parents=True, exist_ok=True)
(OUT / "illustration-before.svg").write_text(svg(before()))
for name, layers in [("california_native", native()), ("modern_low_maintenance", modern()),
                     ("pollinator_cottage", pollinator()), ("family_lawn_lite", family())]:
    (OUT / f"illustration-after-{name}.svg").write_text(svg(layers))
print("ok")
