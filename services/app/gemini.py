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


def edit_image(photo, instruction, timeout=90):
    """Send the photo plus an edit instruction. Returns (image bytes, mime type)."""
    body = {
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(photo).decode("ascii")}},
            {"text": instruction},
        ]}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    url = API.format(model=os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-image"))
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key()},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as err:
        detail = err.read()[:300].decode("utf-8", "replace")
        if err.code in (408, 429, 500, 502, 503, 504):
            raise GeminiTransient(f"HTTP {err.code}") from err
        raise GeminiError(f"HTTP {err.code}: {detail}") from err
    except (urllib.error.URLError, TimeoutError) as err:
        raise GeminiTransient(str(err)) from err
    return extract_image(result)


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
