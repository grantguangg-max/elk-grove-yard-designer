"""Makes the small plant photos of the printable plan (ADR-0068): web/plants/, web/plantphotos.js and web/photo-credits.html.

scripts/plant_photos.json says which photo each plant on our list gets. All of them come from iNaturalist's open data (a public S3 bucket) and
are free for commercial use: CC0 (no rights reserved) or CC BY (credit needed, given on the credits page). Each one was picked by eye.
Needs Pillow and the internet, no key and no cost: python scripts/make_plant_photos.py            (only fetches the ones that are missing)
"""
import html
import io
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))
import plants  # noqa: E402

LIST = ROOT / "scripts" / "plant_photos.json"
OUT = ROOT / "web" / "plants"
SIZE = (600, 360)
LICENSES = {"CC0": "https://creativecommons.org/publicdomain/zero/1.0/", "CC BY": "https://creativecommons.org/licenses/by/4.0/"}


def cut(picture, center=(0.5, 0.5), zoom=1.0):
    """The largest 5:3 piece around `center` (shares of the picture), `zoom` times closer."""
    w, h = picture.size
    wide = min(w, h * SIZE[0] / SIZE[1]) / zoom
    high = wide * SIZE[1] / SIZE[0]
    x = min(max(center[0] * w - wide / 2, 0), w - wide)
    y = min(max(center[1] * h - high / 2, 0), h - high)
    return picture.crop((round(x), round(y), round(x + wide), round(y + high))).resize(SIZE)


def fetch(item):
    from PIL import Image

    plant, p = item
    path = OUT / f"{plant}.jpg"
    if path.exists():
        return
    address = f"https://inaturalist-open-data.s3.amazonaws.com/photos/{int(p['photo'])}/large.{p['ext']}"
    with urllib.request.urlopen(address, timeout=60) as r:
        picture = Image.open(io.BytesIO(r.read())).convert("RGB")
    cut(picture, p.get("center", (0.5, 0.5)), p.get("zoom", 1.0)).save(path, quality=74, optimize=True, progressive=True)


def script(photos):
    grounds = sorted(p.stem[7:] for p in OUT.glob("ground-*.jpg"))
    return ("// Which plants and grounds have a photo (ADR-0068). Written by scripts/make_plant_photos.py: don't edit by hand.\n"
            "(function () {\n  \"use strict\";\n"
            f"  var PLANTS = {json.dumps(' '.join(sorted(photos)))}.split(\" \");\n"
            f"  var GROUNDS = {json.dumps(' '.join(grounds))}.split(\" \");\n" + """
  // The photo, or the drawing when there is none or it doesn't load. The plant's name stands next to it, so the picture needs no words.
  function photo(file, drawing) {
    var img = document.createElement("img");
    img.alt = ""; img.width = 600; img.height = 360; img.decoding = "async";
    img.addEventListener("error", function () { if (img.parentNode) { img.parentNode.replaceChild(drawing(), img); } });
    img.src = "/plants/" + file + ".jpg";
    return img;
  }
  function plant(look, drawing) { var id = look && look.id; return PLANTS.indexOf(id) >= 0 ? photo(id, drawing) : drawing(); }
  function ground(kind, drawing) { return GROUNDS.indexOf(kind) >= 0 ? photo("ground-" + kind, drawing) : drawing(); }
  function some(plants) { return plants.some(function (pl) { return pl.look && PLANTS.indexOf(pl.look.id) >= 0; }); }
  window.YardVizPhotos = { plant: plant, ground: ground, some: some };
})();
""")


def credits(photos):
    names = {p["id"]: p["name"] for p in plants.catalog()}
    rows = []
    for plant, p in sorted(photos.items(), key=lambda i: names[i[0]].lower()):
        source = f"https://www.inaturalist.org/photos/{int(p['photo'])}"
        rows.append(f'          <li><strong>{html.escape(names[plant])}</strong>: <a href="{source}" rel="noopener">photo</a> by {html.escape(p["by"])}, '
                    f'<a href="{LICENSES[p["license"]]}" rel="noopener">{p["license"]}</a></li>')
    page = (ROOT / "web" / "terms.html").read_text()
    start, end = page.index("<main"), page.index("</main>") + len("</main>")
    body = f"""<main class="page">
    <div class="wrap">
        <h1>Plant photo credits</h1>
        <p>The plant photos in our plans were taken by people who share them on iNaturalist. Thank you. We cropped each one and made it smaller. The people who took them have no connection with YardViz and don't endorse it.</p>
        <p>For some garden varieties the photo shows the species or a close relative, so leaf and flower color can differ from the plant you buy.</p>
        <p>The pictures of ground, stone and lights are cut from YardViz designs.</p>
        <ul>
{chr(10).join(rows)}
        </ul>
    </div>
  </main>"""
    page = page[:start] + body + page[end:]
    page = re.sub(r"<title>.*?</title>", "<title>Plant photo credits | YardViz</title>", page)
    page = re.sub(r'(<meta name="description" content=")[^"]*', r"\1Who took the plant photos in YardViz plans, with their licenses.", page)
    return page.replace("https://yardviz.com/terms.html", "https://yardviz.com/photo-credits.html")


if __name__ == "__main__":
    photos = json.loads(LIST.read_text())
    OUT.mkdir(exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, photos.items()))
    for old in OUT.glob("*.jpg"):
        if old.stem not in photos and not old.stem.startswith("ground-"):
            print("not on the list:", old.name)
    (ROOT / "web" / "plantphotos.js").write_text(script(photos))
    (ROOT / "web" / "photo-credits.html").write_text(credits(photos))
    print(len(photos), "plants with a photo")
