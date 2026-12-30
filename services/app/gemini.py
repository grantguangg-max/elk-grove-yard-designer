"""Image editing with Google's Nano Banana 3 (gemini-nano-banana-3, ADR-0032).

Called directly over HTTPS with the standard library (no extra packages).
The API key lives in SSM Parameter Store as a SecureString; only the worker's
role can read and decrypt it. See ADR-0009.
"""
import base64
import json
import os
import re
import time
import urllib.error
import urllib.request

from common import client, log

API = "https://generativelanguage.googleapis.com/v1/models/{model}:generateContent"
_key = {"value": None, "loaded": 0}


class GeminiTransient(Exception):
    """Rate limit or server error: worth a retry."""


class GeminiBlocked(Exception):
    """Gemini declined to produce an image (safety filters)."""


class GeminiError(Exception):
    """Anything else (bad key, billing, bad request): fail the design and alert."""


class GeminiNoImage(GeminiError):
    """It answered without a picture and without a reason."""


def api_key():
    # Cache for 15 minutes so a rotated key is picked up without a deploy.
    if not _key["value"] or time.time() - _key["loaded"] > 900:
        response = client("ssm").get_parameter(Name=os.environ["GEMINI_KEY_PARAM"], WithDecryption=True)
        _key.update(value=response["Parameter"]["Value"].strip(), loaded=time.time())
    return _key["value"]


def _jpeg_part(data):
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(data).decode("ascii")}}


SPENDING_CAP = re.compile(r"spend(ing)?[ -](cap|limit)", re.I)


def _reason(body):
    """Google's own explanation of an error, short enough for one log line."""
    text = body.decode("utf-8", "replace")
    try:
        text = str(json.loads(text)["error"]["message"])
    except (ValueError, KeyError, TypeError):
        pass
    return " ".join(text.split())[:300]


def _post(model, body, timeout, api=API):
    request = urllib.request.Request(
        api.format(model=model), data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key()},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as err:
        detail = _reason(err.read())
        if err.code == 429 and SPENDING_CAP.search(detail):
            # Our own monthly cap (ADR-0069). It lasts until somebody raises it or the month ends, so a retry can't help.
            raise GeminiError(f"HTTP 429: {detail}") from err
        if err.code in (408, 429, 500, 502, 503, 504):
            raise GeminiTransient(f"HTTP {err.code}: {detail}") from err
        raise GeminiError(f"HTTP {err.code}: {detail}") from err
    except (urllib.error.URLError, TimeoutError) as err:
        raise GeminiTransient(str(err)) from err


def edit_image(photo, instruction, timeout=90, extra_images=()):
    """Send the photo (plus any extra images, such as the marked-area map) and an
    edit instruction. Returns (image bytes, mime type)."""
    parts = [_jpeg_part(photo)] + [_jpeg_part(img) for img in extra_images] + [{"text": instruction}]
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    model = os.environ.get("GEMINI_MODEL", "gemini-nano-banana-3")
    try:
        return extract_image(_draw(model, body, timeout))
    except GeminiNoImage:
        # v25.4: now and then the answer is empty (NO_IMAGE) for a photo it draws fine a minute later.
        return extract_image(_draw(model, body, timeout))


_image_api = {"url": None}


def _draw(model, body, timeout):
    """v26: a new model can be served at the beta address first. Remembers which one answered."""
    try:
        return _post(model, body, timeout, api=_image_api["url"] or API)
    except GeminiError as err:
        if "HTTP 404" not in str(err) or _image_api["url"]:
            raise
        answer = _post(model, body, timeout, api=API_BETA)
        _image_api["url"] = API_BETA
        return answer


# ---------- automatic area suggestion (ADR-0018) ----------

API_BETA = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
SEGMENT_PROMPT = (
    "Give the segmentation masks for these kinds of things in this home's yard. "
    'Kind "area": the ground-level parts a landscaper could replant: lawn, low planting beds, groundcover, bare soil, '
    "mulch and gravel areas. Every separate piece is its own entry, small ones too: the ground on the far side of the "
    "driveway, beside the house or fence, and the strip between the sidewalk and the curb on each side of the "
    "driveway. Leave out ground that lies in front of another house: that is the neighbor's. "
    'Kind "plant": each shrub, hedge or tree that grows on this lot, including ones against the house walls, one '
    "entry per plant (a row of matching small shrubs may be one entry), at most 8; never a weed. "
    'Kind "walk": each existing walkway, path, stepping-stone path, landing or step on this lot that leads to the '
    "front door, the porch or a gate (not the driveway, the public sidewalk or the street), one entry each, at most 4; "
    "trace only the paving itself. "
    # v25.3: rulers. Their real size is known, so the yard can be measured from them (area.ground_sqft).
    'Kind "garage_door": each garage door of this home, and kind "front_door": its front door. For these two the box '
    "matters most: fit it tightly to the door itself, from its top edge down to the ground; the mask is its four "
    "corners. Leave them out if you can't see them. "
    # v28.1: a lawn runs on to the next house without a line, and asking to stop there didn't help. area.trim_to_lot does it from these.
    'Kind "home": the whole building of this home, garage and porch included, one entry; kind "next_house": each neighboring '
    "house that is visible to the left or right of it, one entry each. For these too only the box matters: tight around the building. "
    "Apart from those boxes, never include the house, garage, porch floor, driveway, sidewalk, curb, street, vehicles, fences, "
    "walls, or anything on a neighbouring property. Trace each outline as a polygon of 8 to 40 points that follows "
    "its real edges (for a plant, from the ground to the top of its leaves); never a plain rectangle. Output a JSON "
    'list of segmentation masks where each entry contains the 2D bounding box in the key "box_2d", the segmentation '
    'mask in key "mask", the text label in the key "label" and the kind in the key "kind". '
    # v25.3: example labels were copied word for word, even for a side yard with no window bed.
    "Each label is 3 to 8 plain words for what the thing is and where it is in this photo (left, middle or right, and "
    "what it is next to). Describe only what you see, and give no two things the same label."
)


# v29.5 (ADR-0060): among all those things a narrow walk along the house was left out, and the design buried it.
WALK_PROMPT = (
    "Find the whole paved way that people walk on from the driveway or the sidewalk to the front door of the home in the middle of this photo: "
    "a concrete, brick, stone or stepping-stone walk, the landing and the steps. Follow it from its start at the driveway or the sidewalk all "
    "the way to the door. It is often a narrow strip of concrete along the front of the house, in the shade, and seen at a low angle, with shrubs "
    "or a bed before it. Give every part of it that you can see, also the narrow and far parts. Where plants hide it, end one piece and start "
    "the next on the other side. Leave out the driveway, the public sidewalk, the street, lawn, plants, mulch, soil and the walls of the house. "
    "Trace only the bare paving, one entry for each piece, at most 4, each as a polygon of 8 to 40 points that follows its real edges. "
    'Output a JSON list where each entry has the 2D bounding box in the key "box_2d", the polygon in the key "mask", 3 to 8 plain words for '
    'what it is and where in the key "label", and "walk" in the key "kind". An empty list if there is none.'
)


# The answer's exact shape, so the model can't send broken JSON or a mask in
# another format (some send a PNG or tokens instead of points).
SEGMENT_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "box_2d": {"type": "ARRAY", "items": {"type": "INTEGER"}},
            "mask": {"type": "ARRAY", "items": {"type": "ARRAY", "items": {"type": "INTEGER"}}},
            "label": {"type": "STRING"},
            "kind": {"type": "STRING", "enum": ["area", "plant", "walk", "garage_door", "front_door", "home", "next_house"]},
        },
        "required": ["box_2d", "mask", "label", "kind"],
    },
}

# Google recommends little or no thinking for segmentation: it is faster and no
# less accurate. Models differ in the levels they accept, so try the fastest the
# model takes ("minimal" is refused by some 3.x Flash models) and remember it.
THINKING_LEVELS = [l.strip() for l in os.environ.get("SEGMENT_THINKING", "low,minimal").split(",") if l.strip()]
_thinking = {"level": None}


def segment_yard(photo, timeout=22, prompt=SEGMENT_PROMPT, schema=None, extra_images=()):
    """Ask Gemini which parts of the photo are replantable yard. Returns its raw list."""
    model = os.environ.get("SEGMENT_MODEL", "gemini-3.8-flash")
    levels = [_thinking["level"]] if _thinking["level"] else THINKING_LEVELS
    result = None
    for level in levels + [""]:
        config = {"responseMimeType": "application/json", "responseSchema": schema or SEGMENT_SCHEMA, "temperature": 0.2}
        if level:
            config["thinkingConfig"] = {"thinkingLevel": level}
        body = {"contents": [{"role": "user", "parts": [_jpeg_part(photo), *(_jpeg_part(i) for i in extra_images), {"text": prompt}]}],
                "generationConfig": config}
        try:
            result = _post(model, body, timeout, api=API_BETA)
        except GeminiError as err:
            if level and "thinking" in str(err).lower():
                continue  # this model refuses that level: try the next
            raise
        _thinking["level"] = level or None
        break
    text = "".join(part.get("text", "") for c in result.get("candidates") or []
                   for part in (c.get("content") or {}).get("parts") or [])
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        raise GeminiError("no segmentation list in the answer")
    try:
        return json.loads(text[start:end + 1])
    except ValueError as err:
        raise GeminiError("unreadable segmentation list: " + text[max(0, start):start + 300]) from err


def extract_image(result):
    blocked = (result.get("promptFeedback") or {}).get("blockReason")
    if blocked:
        raise GeminiBlocked(blocked)
    for candidate in result.get("candidates") or []:
        for part in (candidate.get("content") or {}).get("parts") or []:
            data = part.get("inlineData") or part.get("inline_data")
            if data and data.get("data"):
                mime = data.get("mimeType") or data.get("mime_type") or "image/png"
                return base64.b64decode(data["data"]), mime
    reasons = [c.get("finishReason") for c in result.get("candidates") or []]
    log("gemini_no_image", reasons=reasons)
    if any(r and ("SAFETY" in r or "PROHIBITED" in r or "BLOCK" in r) for r in reasons):
        raise GeminiBlocked(",".join(r for r in reasons if r))
    raise GeminiNoImage(f"no image in response (finish: {reasons})")
