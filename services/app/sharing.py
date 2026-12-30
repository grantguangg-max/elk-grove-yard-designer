"""Share links for finished designs (ADR-0013).

The owner ticks a privacy confirmation and gets https://yardviz.com/s/<id>.
Anyone with the link sees the before/after slider, the plant list and the
ballpark cost; never the owner's email, the address or the uploaded photo.

  SHARE#<id>   share, same expiry as its design (DynamoDB TTL on expires_at)

Public pages are rendered here and cached by CloudFront for a few minutes
(CloudFront /s/* -> HTTP API -> this Lambda). Images are served from the
design's own before/after files, so a share can never outlive its design.
Every public response says noindex: share pages stay out of search engines.
"""
import base64
import html
import os
import secrets
from datetime import datetime, timezone
from urllib.parse import quote

from botocore.exceptions import ClientError

from common import client, log, now, table
from options import rough_reason

SHARE_ID_LEN = 12
SHARE_TEXT = ("My photo doesn't show my house number, license plates or people's faces, "
              "and anyone with the link may see this before and after.")
SITE = "https://yardviz.com"
FILES = {"before.jpg", "after.jpg", "pin.jpg", "card.jpg"}
PAGE_CACHE = "public, max-age=300"
IMAGE_CACHE = "public, max-age=600"


class ShareError(Exception):
    pass


def new_id():
    return secrets.token_hex(SHARE_ID_LEN // 2)


def valid_id(value):
    return isinstance(value, str) and len(value) == SHARE_ID_LEN and all(c in "0123456789abcdef" for c in value)


def url(share_id):
    return f"{SITE}/s/{share_id}"


def summary(design):
    """What the owner's design page shows about its share, or None."""
    share_id = design.get("share_id")
    if not share_id:
        return None
    return {"url": url(share_id), "expires_at": design.get("expires_at")}


# ---------------- owner actions ----------------

def create(user, design, confirmed):
    if design.get("status") != "done":
        raise ShareError("Please wait until this design is finished.")
    if not design.get("before_key"):
        raise ShareError("This older design can't be shared. Try another version to get one you can share.")
    if design.get("share_id"):
        return summary(design)
    if confirmed is not True:
        raise ShareError("Please confirm your photo is OK to share.")
    share_id = new_id()
    t = now()
    table().put_item(
        Item={"pk": f"SHARE#{share_id}", "design_id": design["pk"][7:], "owner": user["pk"],
              "created_at": t, "expires_at": int(design["expires_at"]),
              "consent_text": SHARE_TEXT, "consent_at": t},
        ConditionExpression="attribute_not_exists(pk)",
    )
    try:
        table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET share_id = :s",
                            ConditionExpression="attribute_not_exists(share_id)",
                            ExpressionAttributeValues={":s": share_id})
    except ClientError as err:
        # Shared twice at once: keep the first link, drop this one.
        table().delete_item(Key={"pk": f"SHARE#{share_id}"})
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        design = table().get_item(Key={"pk": design["pk"]})["Item"]
        return summary(design)
    log("share_created", design=design["pk"][7:])
    return summary({**design, "share_id": share_id})


def remove(design):
    share_id = design.get("share_id")
    if share_id:
        table().delete_item(Key={"pk": f"SHARE#{share_id}"})
        table().update_item(Key={"pk": design["pk"]}, UpdateExpression="REMOVE share_id")
        log("share_removed", design=design["pk"][7:])


# ---------------- public pages ----------------

def _load(share_id):
    """(share, design) if the link still works, else None."""
    if not valid_id(share_id):
        return None
    share = table().get_item(Key={"pk": f"SHARE#{share_id}"}).get("Item")
    if not share or int(share.get("expires_at", 0)) <= now():
        return None
    design = table().get_item(Key={"pk": f"DESIGN#{share['design_id']}"}).get("Item")
    if (not design or design.get("share_id") != share_id or design.get("status") != "done"
            or int(design.get("expires_at", 0)) <= now() or not design.get("before_key")):
        return None
    return share, design


def _response(status, body, content_type, cache, binary=False):
    return {
        "statusCode": status,
        "headers": {"Content-Type": content_type, "Cache-Control": cache, "X-Robots-Tag": "noindex"},
        "body": base64.b64encode(body).decode() if binary else body,
        "isBase64Encoded": binary,
    }


def page(share_id):
    found = _load(share_id)
    if not found:
        return _response(410, GONE_PAGE, "text/html; charset=utf-8", "public, max-age=60")
    _, design = found
    log("share_viewed", share=share_id)
    return _response(200, render(share_id, design), "text/html; charset=utf-8", PAGE_CACHE)


def image(share_id, name):
    found = _load(share_id) if name in FILES else None
    if not found:
        return _response(410, GONE_PAGE, "text/html; charset=utf-8", "public, max-age=60")
    _, design = found
    s3 = client("s3")

    def read(key):
        return s3.get_object(Bucket=_bucket(), Key=key)["Body"].read()

    if name == "before.jpg":
        data = read(design["before_key"])
    elif name == "after.jpg":
        data = read(design["design_key"])
    else:
        import share_images  # Pillow lives in a layer; only these two images need it
        before, after = read(design["before_key"]), read(design["design_key"])
        title = _short_title(design)
        data = share_images.tall(before, after, title) if name == "pin.jpg" else share_images.wide(before, after, title)
    return _response(200, data, "image/jpeg", IMAGE_CACHE, binary=True)


def _bucket():
    return os.environ["MEDIA_BUCKET"]


# ---------------- HTML ----------------

def _labels(design):
    labels = (design.get("prefs") or {}).get("labels") or {}
    return labels.get("area") or "Yard", labels.get("style") or "new"


def _short_title(design):
    area, style = _labels(design)
    return f"{area} makeover: {style}"


def _money(n):
    return "${:,.0f}".format(float(n))


def _date(ts):
    # Pacific time, like common.today() (8 hours behind UTC is close enough for a date).
    return datetime.fromtimestamp(int(ts) - 8 * 3600, tz=timezone.utc).strftime("%b %-d, %Y")


def render(share_id, design):
    e = html.escape
    area, style = _labels(design)
    import plan  # v24.3: kept plants marked, phasing without its own prices
    a = plan.public_analysis(design)
    est = plan.costed(design)[1]
    prefs = design.get("prefs") or {}
    link = url(share_id)
    title = f"This {area.lower()}, redesigned in the {style} style"
    desc = (f"A Greater Sacramento {area.lower()}, before and after a YardViz design in the {style} style. "
            "Made with YardViz: upload one photo of your yard and see it redesigned, free.")
    w, h = (design.get("image_size") or [4, 3])[:2]
    plants = "".join(
        f'<li><strong>{e(p.get("name", ""))}</strong>'
        + (f' <span class="water water-{e(p["water"].replace(" ", "-"))}">{e(p["water"])} water</span>' if p.get("water") else "")
        + (' <span class="plant-kept">already in the yard</span>' if p.get("existing") else "")
        + (f' — {e(p.get("why", ""))}' if p.get("why") else "") + "</li>"
        for p in (a.get("plants") or [])[:8] if p.get("name"))
    cost = ""
    if est.get("low") and est.get("high"):
        sqft = prefs.get("sqft")
        basis = f" for {int(est['planted_sqft']):,} sq ft of measured beds" if est.get("measured") else f" for about {int(sqft):,} sq ft" if sqft else ""
        cost = (f'<div class="card sh-card estimate"><h2>Ballpark cost</h2><p class="range">{_money(est["low"])} – {_money(est["high"])}</p>'
                f'<p class="hint">A rough installed range{e(basis)} in the {e(style)} style. Real quotes vary.</p></div>')
    why = rough_reason(prefs)
    rough = f'<p class="notice">{e(why[0].upper() + why[1:])}, so this design, its plants and its cost may not be accurate.</p>' if why else ""
    pin_text = f"{area} makeover: {style} style, Greater Sacramento. Made with YardViz."
    share_links = (
        f'<a class="sh-btn" href="https://www.facebook.com/sharer/sharer.php?u={quote(link, safe="")}" target="_blank" rel="noopener">Facebook</a>'
        f'<a class="sh-btn" href="https://www.pinterest.com/pin/create/button/?url={quote(link, safe="")}'
        f'&amp;media={quote(link + "/pin.jpg", safe="")}&amp;description={quote(pin_text, safe="")}" target="_blank" rel="noopener">Pinterest</a>'
        f'<a class="sh-btn" href="mailto:?subject={quote("Look at this yard makeover")}&amp;body={quote(link)}">Email</a>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)} | YardViz</title>
  <meta name="description" content="{e(desc)}">
  <meta name="robots" content="noindex">
  <meta name="theme-color" content="#F3F8F1">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="YardViz">
  <meta property="og:url" content="{link}">
  <meta property="og:title" content="{e(title)}">
  <meta property="og:description" content="Drag the slider to see the before and after. Made with YardViz, free for Greater Sacramento homeowners.">
  <meta property="og:image" content="{link}/card.jpg">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="twitter:card" content="summary_large_image">
  <link rel="preload" href="/fonts/plus-jakarta-sans-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="/styles.css">
</head>
<body class="sh">
  <header class="top">
    <div class="wrap">
      <a class="logo" href="/">{LOGO}YardViz</a>
      <nav class="nav" aria-label="Main"><a class="pill rb-pill" href="/design.html">Design my yard free</a></nav>
    </div>
  </header>
  <main class="wrap sh-main">
    <span class="eyebrow">Made with YardViz · Greater Sacramento</span>
    <h1>{e(title)}</h1>
    <p class="rb-lead">{e(a.get("design_summary") or "")}</p>
    <div class="compare sh-compare" data-compare data-start="50" style="aspect-ratio: {int(w)} / {int(h)}">
      <img class="compare-before" src="/s/{share_id}/before.jpg" alt="The {e(area.lower())} before" width="{int(w)}" height="{int(h)}">
      <img class="compare-after" src="/s/{share_id}/after.jpg" alt="The same {e(area.lower())} as a YardViz design concept in the {e(style)} style" width="{int(w)}" height="{int(h)}">
      <div class="compare-line"></div>
      <div class="compare-handle"></div>
      <span class="compare-tag compare-tag-before">Before</span>
      <span class="compare-tag compare-tag-after">After</span>
    </div>
    <p class="hint">Drag the line to compare. A YardViz design concept, shown about three years after planting, not a construction plan.</p>
    {rough}
    <div class="sh-share" aria-label="Share this design">
      <button type="button" class="sh-btn sh-native" hidden>Share…</button>
      <button type="button" class="sh-btn sh-copy" data-url="{link}">Copy link</button>
      {share_links}
      <span class="sh-status" role="status" aria-live="polite"></span>
    </div>
    <div class="sh-grid">
      <div class="card sh-card"><h2>Plants in this design</h2><ul class="plants">{plants}</ul></div>
      {cost}
    </div>
    <section class="rb-final sh-final">
      <div>
        <h2>See your own yard redesigned. Free.</h2>
        <p>Upload one photo of your Greater Sacramento yard. In a minute or two, get a design, a plant list and a ballpark cost.</p>
      </div>
      <a class="button rb-white" href="/design.html">Design my yard free</a>
    </section>
  </main>
  <footer>
    <div class="wrap">
      <p class="small">Shared by the homeowner. This link stops working on {_date(design["expires_at"])}. YardViz is an independent design tool, not a contractor. See something that shouldn't be here? Email <a href="mailto:grant@yardviz.com?subject={quote("Report shared design " + share_id)}">grant@yardviz.com</a>.</p>
      <p class="small"><a href="/">Home</a> · <a href="/demo.html">Sample yard</a> · <a href="/rebate.html">Sacramento lawn rebate</a> · <a href="/landscapers.html">For landscapers</a> · <a href="/terms.html">Terms</a> · <a href="/privacy.html">Privacy Policy</a> · <a href="mailto:grant@yardviz.com">grant@yardviz.com</a> · © 2026 YardViz</p>
    </div>
  </footer>
  <script src="/compare.js" defer></script>
  <script src="/share.js" defer></script>
{CF_TAG}</body>
</html>"""


# Cloudflare Web Analytics (cookieless visit counts); the token is public by design.
CF_TAG = ("  <script type=\"module\" src=\"https://static.cloudflareinsights.com/beacon.min.js\" "
          "data-cf-beacon='{\"token\": \"%s\"}'></script>\n" % "d9de8f88e9864820b44b82a3a07962fb")

LOGO = ('<svg viewBox="0 0 24 24" fill="none" stroke="#1B6B43" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true"><path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 '
        '4.18 2 8 0 5.5-4.78 10-10 10Z"/><path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12"/></svg>')

GONE_PAGE = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>This design is no longer shared | YardViz</title>
  <meta name="robots" content="noindex">
  <link rel="stylesheet" href="/styles.css">
</head>
<body class="sh">
  <header class="top"><div class="wrap"><a class="logo" href="/">{LOGO}YardViz</a></div></header>
  <main class="wrap sh-main sh-gone">
    <h1>This design is no longer shared.</h1>
    <p class="rb-lead">The owner stopped sharing it, or it reached the end of its 90 days.</p>
    <p><a class="button" href="/design.html">Design my own yard free</a></p>
  </main>
{CF_TAG}</body>
</html>"""
