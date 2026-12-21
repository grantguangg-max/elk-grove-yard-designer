"""YardViz HTTP API (API Gateway HTTP API, payload format 2.0).

Routes (all under /api, reached through CloudFront on yardviz.com):
  POST /api/auth/start             email a one-time sign-in link
  GET  /api/auth/verify            check the link, start a session (cookie)
  GET  /api/verify                 same as above (links from the first release)
  POST /api/auth/logout            end the session
  GET  /api/me                     who is signed in, quota left, recent designs
  GET  /api/partners               landscapers a homeowner can pick
  POST /api/uploads                presigned S3 POST for one yard photo
  POST /api/photos/check           quick check of an uploaded photo (+ pre-filled choices)
  GET  /api/photos/{id}            a checked photo again (to change choices and redo)
  POST /api/designs                start a design from a checked photo (queued)
  GET  /api/designs/{id}           status and results
  POST /api/designs/{id}/variant   another version: same photo and choices, new seed
  POST /api/designs/{id}/quote     send a quote request
  POST /api/pass/checkout          start buying the Project Pass (returns the Stripe link)
  POST /api/pass/confirm           back from Stripe: check the payment, turn the pass on
  POST /api/designs/{id}/share     owner: make a share link (after a privacy confirmation)
  POST /api/designs/{id}/unshare   owner: stop sharing
  GET  /s/{id}                     public share page (HTML, noindex; CloudFront caches it)
  GET  /s/{id}/{file}              its images: before.jpg, after.jpg, pin.jpg, card.jpg
  POST /api/chat                   help chat: answer one question (signed in or not; see chat.py)
  POST /api/chat/handoff           help chat: email Grant the conversation and the visitor's note
  GET  /api/designs/{id}/plan      Project Pass: printable plan, shopping list, rebate pack, downloads
  POST /api/event                  funnel step seen in the browser (counts only; see funnel.py)

Data lives in one DynamoDB table (single-table design):
  <sha256(email)>              user
  SESSION#<sha256(session)>    session, 7-day TTL
  PHOTO#<id>                   checked photo, 30-day TTL (the photo itself lives in S3)
  DESIGN#<id>                  design, 90-day TTL
  QUOTA#<day>#<user|ALL>       daily design counters, 2-day TTL
  QUOTA#<day>#CHECK#<user|ALL> daily photo-check counters, 2-day TTL
  ORDER#<id>                   Project Pass purchase (see passes.py)
  SHARE#<id>                   share link, same expiry as its design (see sharing.py)
  CHATLOG#<id>                 help chat conversation, 30-day TTL (see chat.py)

Error codes avoid 403/404: CloudFront replaces those with the site's 404 page.
"""
import base64
import hmac
import json
import os
import re
import secrets
import time
import uuid
from pathlib import Path

from botocore.exceptions import ClientError

import emails
import estimate
import passes
import chat
import funnel
import photo_check
import plan
import sharing
from common import client, email_id, json_response, log, now, redirect, sha256, table, today
from options import InvalidPrefs, validate_prefs

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
ZIP_RE = re.compile(r"^\d{5}$")
PHONE_RE = re.compile(r"^[0-9()+.\- ]{7,20}$")
ID_RE = re.compile(r"^[0-9a-f]{64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
DESIGN_ID_RE = re.compile(r"^[0-9a-f]{32}$")
PHOTO_TTL = 30 * 24 * 3600

LINK_TTL = 48 * 3600
UNVERIFIED_TTL = 7 * 24 * 3600
SESSION_TTL = 7 * 24 * 3600
RESEND_COOLDOWN = 60
DESIGN_TTL = 90 * 24 * 3600
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
COOKIE = "yv_session"

TERMS_TEXT = "Agreed to the YardViz Terms of Use and Privacy Policy."
UPDATES_TEXT = "Send me occasional YardViz updates. I can unsubscribe at any time."

_partners = None
_switch = {"value": None, "checked": 0}


def handler(event, context):
    route = event.get("routeKey", "")
    routes = {
        "POST /api/auth/start": auth_start,
        "GET /api/auth/verify": auth_verify,
        "GET /api/verify": auth_verify,
        "POST /api/auth/logout": auth_logout,
        "GET /api/me": me,
        "GET /api/partners": list_partners,
        "POST /api/uploads": create_upload,
        "POST /api/photos/check": check_photo,
        "GET /api/photos/{id}": get_photo,
        "POST /api/designs": create_design,
        "GET /api/designs/{id}": get_design,
        "POST /api/designs/{id}/variant": create_variant,
        "POST /api/designs/{id}/quote": request_quote,
        "POST /api/pass/checkout": start_pass_checkout,
        "POST /api/pass/confirm": confirm_pass,
        "POST /api/designs/{id}/share": share_design,
        "POST /api/designs/{id}/unshare": unshare_design,
        "GET /s/{id}": share_page,
        "GET /s/{id}/{file}": share_file,
        "POST /api/chat": chat_message,
        "POST /api/chat/handoff": chat_handoff,
        "GET /api/designs/{id}/plan": design_plan,
        "POST /api/event": browser_event,
    }
    fn = routes.get(route)
    if not fn:
        return json_response(400, {"error": "Unknown request."})
    try:
        return fn(event)
    except BadRequest as err:
        return json_response(400, {"error": str(err)})
    except Unauthorized:
        return json_response(401, {"error": "Please sign in again."})


class BadRequest(Exception):
    pass


class Unauthorized(Exception):
    pass


# ---------------- sign-in ----------------

def auth_start(event):
    form = _body(event)
    if str(form.get("website", "")).strip():  # honeypot
        log("honeypot")
        return json_response(200, {"ok": True, "message": CHECK_INBOX})
    email = str(form.get("email", "")).strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise BadRequest("Please enter a valid email address.")
    if form.get("agree") is not True:
        raise BadRequest("Please agree to the Terms of Use and Privacy Policy.")
    wants_updates = form.get("updates") is True

    pk = email_id(email)
    t = now()
    token = secrets.token_urlsafe(32)
    existing = table().get_item(Key={"pk": pk}).get("Item")
    verified = bool(existing and existing.get("status") == "verified")

    sets = [
        "email = :email", "login_token_hash = :h", "login_expires = :lx", "sent_at = :now",
        "created_at = if_not_exists(created_at, :now)", "#s = if_not_exists(#s, :pending)",
        "terms_text = :terms", "terms_at = :now",
    ]
    values = {
        ":email": email, ":h": sha256(token), ":lx": t + LINK_TTL, ":now": t,
        ":pending": "pending", ":terms": TERMS_TEXT, ":cooldown": t - RESEND_COOLDOWN,
    }
    if not verified:
        sets.append("expires_at = :ttl")
        values[":ttl"] = t + UNVERIFIED_TTL
    if wants_updates:
        sets += ["updates_opt_in = :true", "updates_text = :updates", "updates_at = :now"]
        values.update({":true": True, ":updates": UPDATES_TEXT})
    try:
        table().update_item(
            Key={"pk": pk},
            UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="attribute_not_exists(pk) OR sent_at < :cooldown",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues=values,
        )
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            log("signin_cooldown", id=pk[:12])
            return json_response(200, {"ok": True, "message": CHECK_INBOX})
        raise

    link = f"{emails.site()}/api/auth/verify?id={pk}&t={token}"
    try:
        emails.sign_in_link(email, link)
    except ClientError as err:
        log("ses_error", id=pk[:12], code=_code(err))
        # A failed send shouldn't block a retry for a minute.
        table().update_item(Key={"pk": pk}, UpdateExpression="SET sent_at = :zero",
                            ExpressionAttributeValues={":zero": 0})
        return json_response(502, {"error": "We couldn't send the email. Please try again in a few minutes."})
    log("signin_sent", id=pk[:12], new=not existing)
    funnel.count("signin_requested", pk)
    return json_response(200, {"ok": True, "message": CHECK_INBOX})


CHECK_INBOX = "Check your inbox for a sign-in link. It can take a minute, and may land in spam."


def auth_verify(event):
    params = event.get("queryStringParameters") or {}
    pk, token = params.get("id", ""), params.get("t", "")
    if not ID_RE.match(pk) or not TOKEN_RE.match(token):
        return redirect("/verified.html?status=invalid")
    user = table().get_item(Key={"pk": pk}).get("Item")
    if not user or not hmac.compare_digest(user.get("login_token_hash", ""), sha256(token)):
        return redirect("/verified.html?status=invalid")
    t = now()
    if t > int(user.get("login_expires", 0)):
        return redirect("/verified.html?status=expired")
    try:
        table().update_item(
            Key={"pk": pk},
            UpdateExpression="SET #s = :verified, verified_at = if_not_exists(verified_at, :now), "
            "last_login = :now REMOVE login_token_hash, login_expires, expires_at",
            ConditionExpression="login_token_hash = :h",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":verified": "verified", ":now": t, ":h": sha256(token)},
        )
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            return redirect("/verified.html?status=invalid")
        raise
    funnel.count("signed_in", pk)
    session = secrets.token_urlsafe(32)
    table().put_item(Item={
        "pk": f"SESSION#{sha256(session)}", "user": pk, "created_at": t, "expires_at": t + SESSION_TTL,
    })
    log("signin_ok", id=pk[:12])
    return redirect("/design.html", cookies=[_cookie(session, SESSION_TTL)])


def auth_logout(event):
    session = _cookies(event).get(COOKIE)
    if session:
        table().delete_item(Key={"pk": f"SESSION#{sha256(session)}"})
    return json_response(200, {"ok": True}, cookies=[_cookie("", 0)])


def _cookie(value, max_age):
    return f"{COOKIE}={value}; Path=/api; Max-Age={max_age}; HttpOnly; Secure; SameSite=Lax"


def _cookies(event):
    jar = {}
    for raw in event.get("cookies") or []:
        name, _, value = raw.partition("=")
        jar[name.strip()] = value.strip()
    return jar


def _require_user(event):
    session = _cookies(event).get(COOKIE)
    if not session or not TOKEN_RE.match(session):
        raise Unauthorized()
    item = table().get_item(Key={"pk": f"SESSION#{sha256(session)}"}).get("Item")
    if not item or int(item.get("expires_at", 0)) < now():
        raise Unauthorized()
    user = table().get_item(Key={"pk": item["user"]}).get("Item")
    if not user or user.get("status") != "verified":
        raise Unauthorized()
    return user


# ---------------- account ----------------

def me(event):
    user = _require_user(event)
    ids = list(user.get("design_ids", []))[-10:][::-1]
    designs = []
    if ids:
        keys = [{"pk": f"DESIGN#{i}"} for i in ids]
        found = client("dynamodb").batch_get_item(RequestItems={
            os.environ["TABLE_NAME"]: {
                "Keys": [{"pk": {"S": k["pk"]}} for k in keys],
                "ProjectionExpression": "pk, #s, created_at, style_label, area_label",
                "ExpressionAttributeNames": {"#s": "status"},
            }
        })["Responses"].get(os.environ["TABLE_NAME"], [])
        by_id = {f["pk"]["S"][7:]: f for f in found}
        for i in ids:
            f = by_id.get(i)
            if f:
                designs.append({
                    "id": i,
                    "status": f.get("status", {}).get("S"),
                    "created_at": int(f.get("created_at", {}).get("N", "0")),
                    "style": f.get("style_label", {}).get("S"),
                    "area": f.get("area_label", {}).get("S"),
                })
    used = _quota_used(user["pk"])
    limit = _daily_limit(user)
    return json_response(200, {
        "email": user["email"],
        "designs": designs,
        "designs_left_today": max(0, limit - used),
        "daily_limit": limit,
        "designs_enabled": _designs_enabled(),
        "last_prefs": user.get("last_prefs"),
        "pass": passes.offer(user),
    })


def start_pass_checkout(event):
    user = _require_user(event)
    until = passes.active_until(user)
    if until:
        raise BadRequest(f"Your Project Pass is already active until {passes.date_label(until)}.")
    url = passes.start_checkout(user)
    if url:
        funnel.count("checkout_started", user["pk"])
    if not url:
        return json_response(503, {"error": "The Project Pass isn't available right now. Please try again later."})
    return json_response(200, {"url": url})


def confirm_pass(event):
    user = _require_user(event)
    try:
        status = passes.confirm(user, str(_body(event).get("session_id", "")))
    except passes.PassError as err:
        raise BadRequest(str(err))
    return json_response(200, {"status": status})


def list_partners(event):
    return json_response(200, {"partners": [
        {k: p.get(k) for k in ("id", "name", "cities", "license", "website", "blurb")}
        for p in _load_partners()
    ]})


def _load_partners():
    global _partners
    if _partners is None:
        _partners = json.loads((Path(__file__).parent / "partners.json").read_text())
    return _partners


# ---------------- uploads and designs ----------------

def create_upload(event):
    user = _require_user(event)
    _check_can_design(user)
    key = f"uploads/{user['pk'][:16]}/{uuid.uuid4().hex}.jpg"
    post = client("s3").generate_presigned_post(
        Bucket=os.environ["MEDIA_BUCKET"],
        Key=key,
        Fields={"Content-Type": "image/jpeg"},
        Conditions=[{"Content-Type": "image/jpeg"}, ["content-length-range", 1000, MAX_UPLOAD_BYTES]],
        ExpiresIn=300,
    )
    return json_response(200, {"url": post["url"], "fields": post["fields"], "key": key})


def check_photo(event):
    user = _require_user(event)
    form = _body(event)
    key = str(form.get("key", ""))
    if not re.fullmatch(rf"uploads/{user['pk'][:16]}/[0-9a-f]{{32}}\.jpg", key):
        raise BadRequest("Please upload your photo again.")
    if not _within(f"QUOTA#{today()}#CHECK#{user['pk']}", int(os.environ.get("DAILY_PHOTO_CHECKS_PER_USER", "15"))) \
            or not _within(f"QUOTA#{today()}#CHECK#ALL", int(os.environ.get("DAILY_PHOTO_CHECKS_TOTAL", "300"))):
        raise BadRequest("You've checked a lot of photos today. Please try again tomorrow.")

    bucket = os.environ["MEDIA_BUCKET"]
    s3 = client("s3")
    try:
        raw = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except ClientError:
        raise BadRequest("We couldn't find your photo. Please upload it again.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise BadRequest("That photo is too large.")
    try:
        photo, width, height = photo_check.clean(raw)
        photo_check.moderate(photo)
    except photo_check.PhotoRejected as err:
        s3.delete_object(Bucket=bucket, Key=key)
        return json_response(200, {"verdict": "reject", "message": str(err)})

    try:
        result = photo_check.decide(photo_check.ask_model(photo))
    except ClientError as err:
        log("photo_check_error", code=_code(err))
        return json_response(503, {"error": "Our photo check is busy. Please try again in a minute."})
    except ValueError:
        log("photo_check_unreadable")
        result = {"verdict": "ok", "warnings": [], "privacy": [], "summary": "", "tip": "",
                  "prefill": {"keep_candidates": []}}

    if result["verdict"] == "reject":
        s3.delete_object(Bucket=bucket, Key=key)
        log("photo_rejected")
        return json_response(200, result)

    _forget_replaced_photo(user, str(form.get("replaces", "")))
    photo_id = uuid.uuid4().hex
    clean_key = f"clean/{photo_id}.jpg"
    s3.put_object(Bucket=bucket, Key=clean_key, Body=photo, ContentType="image/jpeg")
    s3.delete_object(Bucket=bucket, Key=key)
    t = now()
    table().put_item(Item={
        "pk": f"PHOTO#{photo_id}", "owner": user["pk"], "clean_key": clean_key,
        "size": f"{width}x{height}", "check": result, "created_at": t, "expires_at": t + PHOTO_TTL,
    })
    log("photo_checked", photo=photo_id, verdict=result["verdict"], privacy=result["privacy"])
    return json_response(200, {**result, "photoId": photo_id, "photoUrl": _presign_get(clean_key)})


def _forget_replaced_photo(user, photo_id):
    """When a covered-up copy replaces a photo, delete the uncovered one now
    (unless a design already uses it)."""
    if not DESIGN_ID_RE.match(photo_id):
        return
    old = table().get_item(Key={"pk": f"PHOTO#{photo_id}"}).get("Item")
    if old and old.get("owner") == user["pk"] and not old.get("used"):
        client("s3").delete_object(Bucket=os.environ["MEDIA_BUCKET"], Key=old["clean_key"])
        table().delete_item(Key={"pk": old["pk"]})
        log("photo_replaced", photo=photo_id)


def get_photo(event):
    user = _require_user(event)
    photo = _owned(event, user, "PHOTO", "Photo")
    return json_response(200, {**photo["check"], "photoId": photo["pk"][6:],
                               "photoUrl": _presign_get(photo["clean_key"])})


def create_design(event):
    user = _require_user(event)
    form = _body(event)
    photo_id = str(form.get("photoId", ""))
    if not DESIGN_ID_RE.match(photo_id):
        raise BadRequest("Please upload your photo again.")
    photo = table().get_item(Key={"pk": f"PHOTO#{photo_id}"}).get("Item")
    if not photo or photo.get("owner") != user["pk"]:
        raise BadRequest("Please upload your photo again.")
    try:
        prefs = validate_prefs(form, photo["check"].get("prefill", {}).get("keep_candidates", []))
    except InvalidPrefs as err:
        raise BadRequest(PREF_ERRORS.get(str(err), "Please check your choices."))
    _check_can_design(user)
    _consume_quota(user)
    if not user.get("design_ids"):
        funnel.count("first_design", user["pk"])
    design_id = _queue_design(user, photo, prefs)
    # Remember choices (except photo-specific ones) to pre-fill the next design.
    last = {k: v for k, v in prefs.items() if k not in ("keep", "labels", "sqft", "sqft_source", "area", "lawn", "sun")}
    table().update_item(Key={"pk": user["pk"]}, UpdateExpression="SET last_prefs = :p",
                        ExpressionAttributeValues={":p": last})
    return json_response(200, {"id": design_id})


PREF_ERRORS = {
    "sqft": "Size should be between 50 and 20,000 square feet.",
    "area": "Please choose front or back yard.",
    "style": "Please choose a style.",
    "budget": "Please choose a budget, or Not sure yet.",
    "keep": "Please check what you'd like to keep.",
}


def create_variant(event):
    user = _require_user(event)
    design = _owned(event, user, "DESIGN", "Design")
    if design["status"] not in ("done", "failed"):
        raise BadRequest("Please wait until this design is finished.")
    photo = table().get_item(Key={"pk": f"PHOTO#{design.get('photo_id', '')}"}).get("Item")
    if not photo:
        raise BadRequest("The original photo has expired. Please upload it again.")
    _check_can_design(user)
    _consume_quota(user)
    return json_response(200, {"id": _queue_design(user, photo, design["prefs"], variant_of=design["pk"][7:])})


def _queue_design(user, photo, prefs, variant_of=None):
    design_id = uuid.uuid4().hex
    t = now()
    item = {
        "pk": f"DESIGN#{design_id}", "owner": user["pk"], "status": "queued",
        "photo_id": photo["pk"][6:], "clean_key": photo["clean_key"], "prefs": prefs,
        "photo_summary": photo["check"].get("summary", ""),
        "created_at": t, "expires_at": t + DESIGN_TTL,
        "style_label": prefs["labels"]["style"], "area_label": prefs["labels"]["area"],
    }
    if variant_of:
        item["variant_of"] = variant_of
    table().put_item(Item=item)
    table().update_item(Key={"pk": photo["pk"]}, UpdateExpression="SET used = :t",
                        ExpressionAttributeValues={":t": True})
    table().update_item(
        Key={"pk": user["pk"]},
        UpdateExpression="SET design_ids = list_append(if_not_exists(design_ids, :empty), :id)",
        ExpressionAttributeValues={":empty": [], ":id": [design_id]},
    )
    client("sqs").send_message(QueueUrl=os.environ["QUEUE_URL"], MessageBody=json.dumps({"id": design_id}))
    log("design_queued", design=design_id, style=prefs["style"], variant=bool(variant_of))
    return design_id


def get_design(event):
    user = _require_user(event)
    design = _owned(event, user, "DESIGN", "Design")
    out = {
        "id": design["pk"][7:],
        "status": design["status"],
        "message": design.get("message"),
        "prefs": design["prefs"],
        "photo_id": design.get("photo_id"),
        "created_at": design["created_at"],
        "quote_requested": "quote_at" in design,
        "share": sharing.summary(design),
        "estimate_parts": _estimate_parts(design),
        "grass_sqft": _grass(design),
        "shopping_ready": bool(design.get("shopping")),
        "shareable": design["status"] == "done" and bool(design.get("before_key")),
    }
    if design["status"] == "done":
        out.update({
            "analysis": design.get("analysis"),
            "estimate": design.get("estimate"),
            "quality": design.get("quality"),
            # Designs made since v6 have a matching "before" saved with them (same
            # size, lined up); older ones fall back to the uploaded photo.
            "before_url": _presign_get(design.get("before_key") or design["clean_key"]),
            "after_url": _presign_get(design["design_key"]),
            "image_size": design.get("image_size"),
        })
    return json_response(200, out)


def share_design(event):
    user = _require_user(event)
    design = _owned(event, user, "DESIGN", "Design")
    try:
        share = sharing.create(user, design, _body(event).get("confirm"))
    except sharing.ShareError as err:
        raise BadRequest(str(err))
    return json_response(200, {"share": share})


def unshare_design(event):
    user = _require_user(event)
    design = _owned(event, user, "DESIGN", "Design")
    sharing.remove(design)
    return json_response(200, {"share": None})


def _estimate_parts(design):
    prefs = design.get("prefs") or {}
    try:
        return estimate.parts(prefs) if design.get("status") == "done" else []
    except (KeyError, ValueError, TypeError):
        return []


def _grass(design):
    try:
        return estimate.grass_sqft(design.get("prefs") or {})
    except (KeyError, ValueError, TypeError):
        return 0


def design_plan(event):
    user = _require_user(event)
    design = _owned(event, user, "DESIGN", "Design")
    if design.get("status") != "done":
        raise BadRequest("Please wait until this design is finished.")
    if not passes.active_until(user):
        return json_response(402, {"error": "The printable plan, shopping list and rebate pack come with the Project Pass.",
                                   "needsPass": True})
    try:
        return json_response(200, plan.full_plan(design))
    except Exception as err:  # noqa: BLE001 - model or data trouble: say so, don't 500
        log("plan_error", design=design["pk"][7:], error=type(err).__name__)
        raise BadRequest("We couldn't build the shopping list just now. Please try again in a minute.")


def browser_event(event):
    name = str(_body(event).get("name", ""))
    if name not in funnel.BROWSER_EVENTS:
        raise BadRequest("Unknown event.")
    user = _optional_user(event)
    who = user["pk"] if user else "ip:" + chat.client_address(event)
    funnel.count(name, who)
    return json_response(200, {"ok": True})


def _optional_user(event):
    try:
        return _require_user(event)
    except Unauthorized:
        return None


def chat_message(event):
    user = _optional_user(event)
    try:
        if user:
            result = chat.message(event, _body(event), user, _daily_limit(user), _quota_used(user["pk"]))
        else:
            result = chat.message(event, _body(event), None)
    except chat.ChatError as err:
        raise BadRequest(str(err))
    return json_response(200, result)


def chat_handoff(event):
    try:
        return json_response(200, chat.handoff(event, _body(event), _optional_user(event)))
    except chat.ChatError as err:
        raise BadRequest(str(err))
    except ClientError as err:
        log("chat_handoff_error", code=_code(err))
        raise BadRequest("That didn't send. Please email grant@yardviz.com directly.")


def share_page(event):
    return sharing.page((event.get("pathParameters") or {}).get("id", ""))


def share_file(event):
    params = event.get("pathParameters") or {}
    return sharing.image(params.get("id", ""), params.get("file", ""))


def request_quote(event):
    user = _require_user(event)
    design = _owned(event, user, "DESIGN", "Design")
    if design["status"] != "done":
        raise BadRequest("Your design isn't ready yet.")
    if "quote_at" in design:
        raise BadRequest("You've already requested quotes for this design.")
    form = _body(event)
    name = " ".join(str(form.get("name", "")).split())[:80]
    phone = str(form.get("phone", "")).strip()[:20]
    zip_code = str(form.get("zip", "")).strip()
    timeline = str(form.get("timeline", "")).strip()[:40]
    notes = " ".join(str(form.get("notes", "")).split())[:1000]
    partner_ids = form.get("partnerIds") or []
    match_me = form.get("matchMe") is True
    if not name:
        raise BadRequest("Please enter your name.")
    if phone and not PHONE_RE.match(phone):
        raise BadRequest("Please check your phone number.")
    if not ZIP_RE.match(zip_code):
        raise BadRequest("Please enter a 5-digit ZIP code.")
    partners = {p["id"]: p for p in _load_partners()}
    if not isinstance(partner_ids, list) or len(partner_ids) > 3 or any(p not in partners for p in partner_ids):
        raise BadRequest("Please pick up to three landscapers.")
    if not partner_ids and not match_me:
        raise BadRequest("Pick at least one landscaper, or ask us to match you.")
    if form.get("consent") is not True:
        raise BadRequest("Please agree to share your request with the landscapers.")

    t = now()
    chosen = [partners[p] for p in partner_ids]
    partner_names = ", ".join(p["name"] for p in chosen)
    request = {
        "name": name, "email": user["email"], "phone": phone, "zip": zip_code,
        "timeline": timeline, "notes": notes, "partner_ids": partner_ids,
        "partner_names": partner_names, "match_me": match_me,
        "consent_text": "Share my photo, design and contact details with the landscapers I picked "
                        "(and, if I asked, with up to three licensed landscapers YardViz matches me with).",
    }
    try:
        table().update_item(
            Key={"pk": design["pk"]},
            UpdateExpression="SET quote_at = :now, quote = :q",
            ConditionExpression="attribute_not_exists(quote_at)",
            ExpressionAttributeValues={":now": t, ":q": request},
        )
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            raise BadRequest("You've already requested quotes for this design.")
        raise

    bucket = os.environ["MEDIA_BUCKET"]
    s3 = client("s3")
    before = s3.get_object(Bucket=bucket, Key=design.get("before_key") or design["clean_key"])["Body"].read()
    after = s3.get_object(Bucket=bucket, Key=design["design_key"])["Body"].read()
    design = {**design, "after_subtype": "png" if design["design_key"].endswith(".png") else "jpeg"}
    recipients = [(p["email"], p["name"]) for p in chosen]
    recipients.append((os.environ["NOTIFY_EMAIL"], ""))  # YardViz always gets a copy
    failed = 0
    for to, partner_name in recipients:
        try:
            emails.quote_request(to, partner_name, request, design, before, after, reply_to=user["email"])
        except ClientError as err:
            failed += 1
            log("quote_email_error", design=design["pk"][7:], code=_code(err))
    try:
        emails.quote_confirmation(user["email"], name, partner_names, match_me)
    except ClientError as err:
        log("quote_confirm_error", code=_code(err))
    log("quote_requested", design=design["pk"][7:], partners=len(chosen), match_me=match_me, failed=failed)
    return json_response(200, {"ok": True})


def _owned(event, user, kind, label):
    item_id = (event.get("pathParameters") or {}).get("id", "")
    if not DESIGN_ID_RE.match(item_id):
        raise BadRequest(f"{label} not found.")
    item = table().get_item(Key={"pk": f"{kind}#{item_id}"}).get("Item")
    if not item or item.get("owner") != user["pk"]:
        raise BadRequest(f"{label} not found.")
    return item


def _presign_get(key):
    return client("s3").generate_presigned_url(
        "get_object", Params={"Bucket": os.environ["MEDIA_BUCKET"], "Key": key}, ExpiresIn=3600
    )


# ---------------- guardrails ----------------

def _designs_enabled():
    """Kill switch: SSM parameter set to anything but 'true' pauses new designs."""
    if time.time() - _switch["checked"] > 60:
        try:
            value = client("ssm").get_parameter(Name=os.environ["DESIGNS_SWITCH_PARAM"])["Parameter"]["Value"]
        except ClientError:
            value = "true"
        _switch.update(value=value.strip().lower() == "true", checked=time.time())
    return _switch["value"]


def _daily_limit(user):
    """Designs a user may start today: the free limit, or more with an active Project Pass."""
    free = int(os.environ.get("DAILY_DESIGNS_PER_USER", "3"))
    return max(free, passes.designs_per_day()) if passes.active_until(user) else free


def _limit_message(user, limit):
    if not passes.active_until(user) and passes.payment_link():
        return (f"You've used today's {limit} free designs. Come back tomorrow, or get the "
                f"Project Pass for {passes.designs_per_day()} designs a day.")
    return f"You've reached today's limit of {limit} designs. Please come back tomorrow."


def _check_can_design(user):
    if not _designs_enabled():
        raise BadRequest("New designs are paused right now. Please try again later.")
    limit = _daily_limit(user)
    if _quota_used(user["pk"]) >= limit:
        raise BadRequest(_limit_message(user, limit))


def _quota_used(user_pk):
    item = table().get_item(Key={"pk": f"QUOTA#{today()}#{user_pk}"}).get("Item")
    return int(item["count"]) if item else 0


def _consume_quota(user):
    """Count this design against the site-wide cap first, then the user's."""
    user_pk = user["pk"]
    user_limit = _daily_limit(user)
    total_limit = int(os.environ.get("DAILY_DESIGNS_TOTAL", "20"))
    day = today()
    if not _increment(f"QUOTA#{day}#ALL", total_limit):
        log("global_cap_reached", day=day)
        raise BadRequest("We've hit today's limit for new designs. Please try again tomorrow.")
    if not _increment(f"QUOTA#{day}#{user_pk}", user_limit):
        _decrement(f"QUOTA#{day}#ALL")
        raise BadRequest(_limit_message(user, user_limit))


def _increment(pk, limit):
    try:
        table().update_item(
            Key={"pk": pk},
            UpdateExpression="ADD #c :one SET expires_at = :ttl",
            ConditionExpression="attribute_not_exists(#c) OR #c < :limit",
            ExpressionAttributeNames={"#c": "count"},
            ExpressionAttributeValues={":one": 1, ":limit": limit, ":ttl": now() + 2 * 86400},
        )
        return True
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            return False
        raise


def _within(pk, limit):
    """Count one photo check; False once the day's limit is reached."""
    return _increment(pk, limit)


def _decrement(pk):
    table().update_item(
        Key={"pk": pk}, UpdateExpression="ADD #c :minus",
        ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":minus": -1},
    )


# ---------------- helpers ----------------

def _body(event):
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    if len(body) > 8192:
        raise BadRequest("Request too large.")
    try:
        data = json.loads(body or "{}")
    except json.JSONDecodeError:
        raise BadRequest("Please send the form as JSON.")
    if not isinstance(data, dict):
        raise BadRequest("Please send the form as JSON.")
    return data


def _code(err):
    return err.response.get("Error", {}).get("Code", "")
