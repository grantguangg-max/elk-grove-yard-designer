"""The quick photo check that runs right after upload (before any image is generated).

Order, cheapest first, each step able to stop:
  1. Strip metadata and check size/shape (pure Python, free)
  2. Inappropriate-content check (Rekognition, ~$0.001)  -> blocks
  3. Claude Haiku looks at the photo (~$0.003): is it a yard, how much of the
     frame is yard, light/framing, front or back, sun, size estimate, things
     worth keeping, and privacy flags (people, house number, license plate).
The pass/warn/ask/reject rules are in code (decide()), not left to the model.
look() fingerprints the photo so a second photo of the same spot can be told
apart from a new view of the yard (ADR-0021).
"""
import io
import re

from ai import ask_json
from common import client, log
from jpeg_tools import BadImage, clean_jpeg
from options import on_this_lot, without_lawn
from plan import shorten

MIN_SIDE = 320
MAX_ASPECT = 2.5
MIN_YARD_FRACTION = 0.25
MIN_SIDE_FRACTION = 0.10     # v27: a narrow side yard is mostly wall, fence and walk, and nobody can step back in one
SMALLEST_SQFT = 50           # the smallest size the form takes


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


def look(photo):
    """A 64-bit difference hash ("dHash") of the photo, as 16 hex digits: shrink to
    9 x 8 grey pixels and note, for each pixel, whether it's brighter than the one
    to its right. Two photos from the same spot differ in few bits; no AI call.
    None if the photo can't be read."""
    try:
        from PIL import Image
        grey = Image.open(io.BytesIO(photo)).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    except (ImportError, OSError, ValueError):
        return None
    px = grey.tobytes()  # one byte per grey pixel, row by row
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | int(px[row * 9 + col] > px[row * 9 + col + 1])
    return f"{bits:016x}"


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
"other_ground": when is_yard is false: true only if the photo was taken outdoors, from the ground, and clearly shows ground that could be planted (lawn, planting beds, bare soil or gravel), such as the entrance or courtyard of a workplace, school, shop or apartment building. false for indoor photos, a person, animal or object up close, a roof or balcony, a street or parking lot that is all paving, and a screenshot, drawing or document. When it is true, answer all the other questions for that ground, and for the building beside it as if it were the house. When is_yard is true: false.
"open_ground": true if the photo was taken outdoors, from the ground, and shows any ground beside a building or in a yard where a planting bed could be made, even a small piece and even if it is paved today (a patio, a courtyard, a driveway, a parking lot). false for indoor photos, also with a view out of a window; a person, animal or object up close; a roof or balcony; a public road; and a screenshot, drawing or document.
"yard_fraction": number 0-1, share of the image that shows ground-level yard or garden area that could be landscaped.
"area_guess": "front", "back", "side" (a narrow side yard between the house and a fence) or "unsure".
"lighting": "good", "dim" or "harsh".
"framing": "good" (whole area visible), "partial" (some of it cut off) or "poor".
"obstruction": short phrase if something big blocks the view (a car, a trash bin, a person), else "".
"garage_open": true if a garage door is open.
"sun_guess": "full_sun", "part_shade", "shade" or "unsure", judged from shadows, trees and structures.
"yard_width_ft", "yard_depth_ft": numbers, the ground you could landscape measured as one rectangle: how wide it is, left to right, on this lot only, and how deep, from the house wall to the sidewalk (or to the curb if there is no sidewalk). In a back yard: how deep from the house or patio to the back fence; if the photo looks toward the house, from the house to where the photo was taken. Measure against things of known size: a two-car garage door is 16 ft wide, a one-car door 8 to 9 ft, a front door 3 ft wide and 7 ft tall, a sidewalk 4 to 5 ft. Photos stretch depth: a front yard that looks deep is usually 15 to 25 ft.
"yard_share": number 0-1, how much of that rectangle is lawn, beds or bare soil, leaving out the driveway, walks, patio and porch.
"strip_sqft": whole number, the planting strip between the sidewalk and the curb if there is one, else 0.
"sqft_confidence": "low", "medium" or "high".
"sqft_basis": short phrase naming the reference you used (for example "two-car driveway about 18 ft wide").
"has_lawn": true if there is grass lawn.
"shows_side_yard": true if a front or back yard photo also clearly shows a side yard (as on a corner lot).
"entry_walk": for a front yard with the front door visible: "none" if no paved walk leads to the front door (people would cross the driveway, lawn or beds), "narrow" if the only walk is under about 3 ft wide or a small landing off the driveway, "good" if a clear walk at least 3 ft wide leads from the sidewalk or driveway to the door; "not_visible" if no front door is visible or this is a back yard. A paved walk from the driveway along the front of the house to the door counts as a walk, even if shrubs hide part of it.
"walk_from_sidewalk": true if a paved walk, with or without steps, already runs from the public sidewalk all the way to the front door, narrow or not; else false.
"keep_candidates": up to 5 short names (2-4 words) of existing features a homeowner might want to keep, such as "Large oak tree" or "Brick walkway". Include the walk to the front door if there is one (for example "Front walk"). Never the lawn: that is asked separately. Only things clearly visible.
"built_things": up to 6 built things that stand in the yard and would stay, each in 2 to 6 words with where it is, such as "wooden raised bed by the fence", "AC unit beside the house", "storage shed at the end". Only raised beds, planter boxes, sheds, gates, AC units, electrical boxes and meters. Not the house, fences, paving, plants or loose things such as pots, bins, hoses, bikes and grills. [] if none.
"people_visible": true if any person is visible.
"house_number_visible": true if a street or house number is readable.
"license_plate_visible": true if a vehicle license plate is readable.
"summary": one friendly sentence describing what the photo shows.
"tip": one short tip to take a better photo, or "" if it's already good.
"reason_if_not": if is_yard is false, one friendly sentence saying what the photo shows instead; else "".
"yard_facts": an object with exactly these keys, only from what you can see. "trees": "large" if a tree big enough to shade part of the yard stands in it, "small" if there are only young or small trees, else "none". "seating": "yes" if chairs, a bench or a table stand in the yard or on a patio in it, "slab" if there is a paved patio or slab without any, else "none". "steps": true if there are steps on the way to the front door. "ground": what covers most of the yard: "lawn", "bare dirt" (soil without grass or plants), "beds" (mulch, gravel or planting) or "paving". "side_walk": for a side yard, "yes" if paving or stepping stones run along it, else "none"."""


def ask_model(photo):
    return ask_json([photo], SYSTEM, QUESTION, max_tokens=1000, temperature=0.2, label="photo_check")


# v25: a front yard estimated from the street kept coming out far too deep (3,100 sq ft for a tract
# lot, which put its cost at $50,000 to $118,000). Above this, a front yard needs high confidence.
FRONT_MAX_SQFT = 2000


def yard_size(low, high, area, confidence):
    if low <= 0 or high < low or high > 20000:
        return 0, 0
    if area == "front" and confidence != "high" and high > FRONT_MAX_SQFT:
        return min(low, round(FRONT_MAX_SQFT * low / high, -1)), FRONT_MAX_SQFT
    return low, high


def measured_size(answer):
    """v25.2: square feet from the width, depth and share the model measured, not from its guess at an
    area: told "500 to 1,500 sq ft is usual", it answered 1,000 for five different homes."""
    def num(key):
        try:
            return max(0.0, float(answer.get(key) or 0))
        except (TypeError, ValueError):
            return 0.0
    area_ = num("yard_width_ft") * num("yard_depth_ft") * min(1.0, num("yard_share")) + min(600.0, num("strip_sqft"))
    if area_ >= 50:
        return int(round(area_ * 0.85, -1)), int(round(area_ * 1.15, -1))
    if answer.get("area_guess") == "side" and area_ >= 5:
        # v27: 18 sq ft beside a walk was thrown out, and the form then priced its usual 600.
        return SMALLEST_SQFT, SMALLEST_SQFT + 10
    return int(num("sqft_low")), int(num("sqft_high"))


# v28.4 (ADR-0048). Asked for ideas with reasons, the model gave nearly every yard a tree and drip lines, in long general sentences.
# Now it only says what it sees, and these rules choose. Best first; the page shows the first three it can offer.
# No artificial turf: it doesn't qualify for the lawn rebate, so the site never brings it up by itself.
def feature_ideas(answer, area, high):
    """[{"feature", "why"}] from the facts in the photo check's answer. high: the yard's size, the upper end."""
    facts = answer.get("yard_facts") if isinstance(answer.get("yard_facts"), dict) else {}
    # "bare dirt" was also said of fresh mulch with young plants: then the other words of the same answer name them.
    said = " ".join([str(answer.get("summary") or ""), *(str(k) for k in answer.get("keep_candidates") or [])])
    young = re.search(r"\b(?:young|new|newly)\b[^.,;]{0,20}\b(?:plant\w*|shrubs?|landscap\w*)\b", said, re.IGNORECASE)
    beds = re.search(r"\b(?:mulch\w*|beds?|plantings?|shrubs?)\b", said, re.IGNORECASE)
    front, back, side = area == "front", area == "back", area == "side"
    sunny, dirt = answer.get("sun_guess") == "full_sun", facts.get("ground") == "bare dirt"
    rules = [
        ("path_walkway", front and answer.get("entry_walk") == "none" and answer.get("walk_from_sidewalk") is not True,
         "No walk to your front door yet"),
        ("path_walkway", side and facts.get("side_walk") == "none", "No paved way through yet"),
        ("patio_seating", back and high >= 150 and facts.get("seating") in ("none", "slab"), "Nowhere to sit yet"),
        ("shade_tree", (front or back) and high >= 300 and sunny and facts.get("trees") == "none", "Full sun and no tree yet"),
        ("lighting", front and facts.get("steps") is True, "Steps on the way to your door"),
        ("drip_irrigation", dirt and not beds, "Easiest to lay before you plant"),
        ("drip_irrigation", bool(young), "Young plants need steady water"),
        ("vegetable_beds", back and high >= 500 and sunny, "Enough sun for vegetables"),
        ("fire_pit", back and high >= 800, "Room for one away from the house"),
    ]
    fits = {}
    for feature, yes, why in rules:
        if yes:
            fits.setdefault(feature, why)
    return [{"feature": f, "why": why} for f, why in fits.items()]


def decide(answer):
    """Turn the model's observations into pass / warn / ask / reject, with messages."""
    def num(key, default=0.0):
        try:
            return float(answer.get(key, default))
        except (TypeError, ValueError):
            return default

    # ADR-0070: outdoor ground that isn't a home's yard gets a question instead of a no.
    not_home = not answer.get("is_yard") and answer.get("other_ground") is True
    paved = False
    # ADR-0071: outdoors, but with little or no open ground. They highlight the area themselves; nothing else is a way in.
    if not answer.get("is_yard") and not not_home and answer.get("open_ground") is True:
        not_home = paved = True
    if not answer.get("is_yard") and not not_home:
        reason = str(answer.get("reason_if_not") or "")[:200]
        return {"verdict": "reject", "message": (
            "This photo doesn't look like a yard. " + reason +
            " Please upload a photo of your front or back yard.").replace("  ", " ").strip()}
    little = paved or num("yard_fraction", 0 if not_home else 1) < (MIN_SIDE_FRACTION if answer.get("area_guess") == "side" else MIN_YARD_FRACTION)
    if little and answer.get("open_ground") is not True:
        return {"verdict": "reject", "message": (
            "Only a small part of this photo shows ground we could plant. Please try another photo, with the lawn or "
            "planting beds filling most of the frame." if not_home else
            "Only a small part of this photo shows the yard. Step back or turn so the yard fills "
            "most of the frame, then try again.")}

    warnings = []
    if answer.get("lighting") == "dim":
        warnings.append("The photo is a bit dark. A daytime photo gives better results.")
    elif answer.get("lighting") == "harsh":
        warnings.append("Strong shadows can confuse the design. Morning or late-afternoon light works best.")
    if answer.get("framing") in ("partial", "poor"):
        warnings.append("Part of the yard looks cut off. Stand by the back door, off to one side, and aim at the far corner."
                        if answer.get("area_guess") == "back" else
                        "Part of the yard looks cut off. Stand farther back to fit the whole area.")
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

    low, high = (0, 0) if paved else measured_size(answer)
    low, high = (int(v) for v in yard_size(low, high, answer.get("area_guess"), answer.get("sqft_confidence")))
    keep = on_this_lot(without_lawn([str(k).strip()[:40] for k in (answer.get("keep_candidates") or []) if str(k).strip()]))[:5]
    seen = answer.get("yard_facts") if isinstance(answer.get("yard_facts"), dict) else {}
    things = answer.get("built_things") if isinstance(answer.get("built_things"), list) else []
    return {
        "verdict": "ask" if not_home or little else "warn" if warnings or privacy else "ok",
        **({"not_home": True} if not_home else {}),
        **({"needs_area": True} if little else {}),
        # v27: named here, before anything is drawn, because a later look at the picture never noticed two lost raised beds.
        "built": [str(x).strip()[:60] for x in things if str(x).strip()][:6],
        "warnings": warnings,
        "privacy": privacy,
        "summary": shorten(answer.get("summary"), 200),
        "tip": shorten(answer.get("tip"), 200),
        "prefill": {
            "area": answer.get("area_guess") if answer.get("area_guess") in ("front", "back", "side") else None,
            "sun": answer.get("sun_guess") if answer.get("sun_guess") in ("full_sun", "part_shade", "shade") else None,
            "sqft_low": low,
            "sqft_high": high,
            "sqft_confidence": answer.get("sqft_confidence") if answer.get("sqft_confidence") in ("low", "medium", "high") else "low",
            "sqft_basis": shorten(answer.get("sqft_basis"), 160),
            "has_lawn": bool(answer.get("has_lawn")),
            "keep_candidates": keep,
            "trees": seen.get("trees") if seen.get("trees") in ("large", "small", "none") else "",
            "feature_ideas": feature_ideas(answer, answer.get("area_guess"), high),
            # ADR-0019 addendum: suggest a path to the front door when there's none.
            # v28: "narrow" for a whole walk with steps got a second walk suggested, and the drawing replaced the first one.
            "entry_walk": ("good" if answer.get("walk_from_sidewalk") is True else answer["entry_walk"])
            if answer.get("entry_walk") in ("none", "narrow", "good") else None,
            # ADR-0020: counted only, to learn how often one photo shows two areas.
            "shows_side_yard": bool(answer.get("shows_side_yard")),
        },
    }
