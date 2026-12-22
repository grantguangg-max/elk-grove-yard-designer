"""The quick photo check that runs right after upload (before any image is generated).

Order, cheapest first, each step able to stop:
  1. Strip metadata and check size/shape (pure Python, free)
  2. Inappropriate-content check (Rekognition, ~$0.001)  -> blocks
  3. Claude Haiku looks at the photo (~$0.003): is it a yard, how much of the
     frame is yard, light/framing, front or back, sun, size estimate, things
     worth keeping, and privacy flags (people, house number, license plate).
The pass/warn/reject rules are in code (decide()), not left to the model.
"""
from ai import ask_json
from common import client, log
from jpeg_tools import BadImage, clean_jpeg

MIN_SIDE = 320
MAX_ASPECT = 2.5
MIN_YARD_FRACTION = 0.25


class PhotoRejected(Exception):
    pass


def clean(raw):
    try:
        photo, width, height = clean_jpeg(raw)
    except BadImage as err:
        raise PhotoRejected("We couldn't read that photo. Please upload a JPEG or PNG photo.") from err
    if min(width, height) < MIN_SIDE:
        raise PhotoRejected("That photo is too small. Please use a larger photo of your yard.")
    if max(width, height) / min(width, height) > MAX_ASPECT:
        raise PhotoRejected("That photo is very wide or tall. Please use a normal photo, not a panorama.")
    return photo, width, height


def moderate(photo):
    labels = client("rekognition").detect_moderation_labels(
        Image={"Bytes": photo}, MinConfidence=80
    ).get("ModerationLabels", [])
    if labels:
        log("moderation_block", labels=[label["Name"] for label in labels][:5])
        raise PhotoRejected("We can't use this photo. Please upload a photo of your yard.")


SYSTEM = (
    "You review homeowners' yard photos for a landscape design service in the Sacramento area. "
    "Be accurate and practical. Answer with JSON only."
)

QUESTION = """Look at this photo and return one JSON object with exactly these keys:
"is_yard": true if it shows the outdoor yard, garden or landscaped area of a home; false otherwise.
"yard_fraction": number 0-1, share of the image that shows ground-level yard or garden area that could be landscaped.
"area_guess": "front", "back" or "unsure".
"lighting": "good", "dim" or "harsh".
"framing": "good" (whole area visible), "partial" (some of it cut off) or "poor".
"obstruction": short phrase if something big blocks the view (a car, a trash bin, a person), else "".
"garage_open": true if a garage door is open.
"sun_guess": "full_sun", "part_shade", "shade" or "unsure", judged from shadows, trees and structures.
"sqft_low", "sqft_high": whole numbers, a realistic range for the landscapable area visible in the photo, in square feet.
"sqft_confidence": "low", "medium" or "high".
"sqft_basis": short phrase naming the reference you used (for example "two-car driveway about 18 ft wide").
"has_lawn": true if there is grass lawn.
"keep_candidates": up to 5 short names (2-4 words) of existing features a homeowner might want to keep, such as "Large oak tree" or "Brick walkway". Only things clearly visible.
"people_visible": true if any person is visible.
"house_number_visible": true if a street or house number is readable.
"license_plate_visible": true if a vehicle license plate is readable.
"summary": one friendly sentence describing what the photo shows.
"tip": one short tip to take a better photo, or "" if it's already good.
"reason_if_not": if is_yard is false, one friendly sentence saying what the photo shows instead; else ""."""


def ask_model(photo):
    return ask_json([photo], SYSTEM, QUESTION, max_tokens=900, temperature=0.2)


def decide(answer):
    """Turn the model's observations into pass / warn / reject, with messages."""
    def num(key, default=0.0):
        try:
            return float(answer.get(key, default))
        except (TypeError, ValueError):
            return default

    if not answer.get("is_yard"):
        reason = str(answer.get("reason_if_not") or "")[:200]
        return {"verdict": "reject", "message": (
            "This photo doesn't look like a yard. " + reason +
            " Please upload a photo of your front or back yard.").replace("  ", " ").strip()}
    if num("yard_fraction", 1) < MIN_YARD_FRACTION:
        return {"verdict": "reject", "message": (
            "Only a small part of this photo shows the yard. Step back or turn so the yard fills "
            "most of the frame, then try again.")}

    warnings = []
    if answer.get("lighting") == "dim":
        warnings.append("The photo is a bit dark. A daytime photo gives better results.")
    elif answer.get("lighting") == "harsh":
        warnings.append("Strong shadows can confuse the design. Morning or late-afternoon light works best.")
    if answer.get("framing") in ("partial", "poor"):
        warnings.append("Part of the yard looks cut off. Stand farther back to fit the whole area.")
    if answer.get("garage_open"):
        warnings.append("Your garage door is open. Close it and retake the photo: designs come out better, "
                        "and your photo won't show what's inside.")
    if str(answer.get("obstruction") or "").strip():
        warnings.append(f"Something blocks part of the view ({str(answer['obstruction'])[:60]}).")

    privacy = []
    if answer.get("people_visible"):
        privacy.append("people")
    if answer.get("house_number_visible"):
        privacy.append("house_number")
    if answer.get("license_plate_visible"):
        privacy.append("license_plate")

    low, high = int(num("sqft_low")), int(num("sqft_high"))
    if low <= 0 or high < low or high > 20000:
        low = high = 0
    keep = [str(k).strip()[:40] for k in (answer.get("keep_candidates") or []) if str(k).strip()][:5]
    return {
        "verdict": "warn" if warnings or privacy else "ok",
        "warnings": warnings,
        "privacy": privacy,
        "summary": str(answer.get("summary") or "")[:200],
        "tip": str(answer.get("tip") or "")[:200],
        "prefill": {
            "area": answer.get("area_guess") if answer.get("area_guess") in ("front", "back") else None,
            "sun": answer.get("sun_guess") if answer.get("sun_guess") in ("full_sun", "part_shade", "shade") else None,
            "sqft_low": low,
            "sqft_high": high,
            "sqft_confidence": answer.get("sqft_confidence") if answer.get("sqft_confidence") in ("low", "medium", "high") else "low",
            "sqft_basis": str(answer.get("sqft_basis") or "")[:100],
            "has_lawn": bool(answer.get("has_lawn")),
            "keep_candidates": keep,
        },
    }
