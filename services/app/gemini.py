"""Image editing with Google's Gemini 3.1 Flash Image ("Nano Banana 2").

Called directly over HTTPS with the standard library (no extra packages).
The API key lives in SSM Parameter Store as a SecureString; only the worker's
role can read and decrypt it. See ADR-0009.
"""
import base64
import json
import os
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


def api_key():
    # Cache for 15 minutes so a rotated key is picked up without a deploy.
    if not _key["value"] or time.time() - _key["loaded"] > 900:
        response = client("ssm").get_parameter(Name=os.environ["GEMINI_KEY_PARAM"], WithDecryption=True)
        _key.update(value=response["Parameter"]["Value"].strip(), loaded=time.time())
    return _key["value"]


def _jpeg_part(data):
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(data).decode("ascii")}}


def _post(model, body, timeout, api=API):
    request = urllib.request.Request(
        api.format(model=model), data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key()},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as err:
        detail = err.read()[:300].decode("utf-8", "replace")
        if err.code in (408, 429, 500, 502, 503, 504):
            raise GeminiTransient(f"HTTP {err.code}") from err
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
    return extract_image(_post(os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-image"), body, timeout))


# ---------- automatic area suggestion (ADR-0018) ----------

API_BETA = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
SEGMENT_PROMPT = (
    "Give the segmentation masks for the ground-level parts of this home's yard that a landscaper could replant: "
    "lawn, low planting beds, groundcover, bare soil, mulch and gravel areas. Do not include the house, garage, "
    "porch, steps, driveway, walkways, sidewalk, curb, street, vehicles, fences, walls, street trees, anything on "
    "a neighbouring property, or shrubs and hedges growing against the house walls. Trace each area's real outline "
    "as a polygon of 8 to 40 points that follows its edges, where it meets the paving, the house and other plants; "
    "never a plain rectangle. Output a JSON list of segmentation masks where each entry contains the 2D bounding "
    'box in the key "box_2d", the segmentation mask in key "mask", and the text label in the key "label". Use '
    'descriptive labels such as "lawn by the sidewalk" or "bed under the front window".'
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
        },
        "required": ["box_2d", "mask", "label"],
    },
}

# Google recommends little or no thinking for segmentation: it is faster and no
# less accurate. Models differ in the levels they accept, so try the fastest the
# model takes ("minimal" is refused by some 3.x Flash models) and remember it.
THINKING_LEVELS = [l.strip() for l in os.environ.get("SEGMENT_THINKING", "low,minimal").split(",") if l.strip()]
_thinking = {"level": None}


def segment_yard(photo, timeout=22):
    """Ask Gemini which parts of the photo are replantable yard. Returns its raw list."""
    model = os.environ.get("SEGMENT_MODEL", "gemini-3.8-flash")
    levels = [_thinking["level"]] if _thinking["level"] else THINKING_LEVELS
    result = None
    for level in levels + [""]:
        config = {"responseMimeType": "application/json", "responseSchema": SEGMENT_SCHEMA, "temperature": 0.2}
        if level:
            config["thinkingConfig"] = {"thinkingLevel": level}
        body = {"contents": [{"role": "user", "parts": [_jpeg_part(photo), {"text": SEGMENT_PROMPT}]}],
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
    raise GeminiError(f"no image in response (finish: {reasons})")
