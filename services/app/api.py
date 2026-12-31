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
  POST /api/designs/{id}/variant   another version: same photo and choices, new seed;
                                   {"fitBudget": true} lightens the choices to fit the budget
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
  POST /api/designs/{id}/yard      Project Pass: keep the tape measurements of the planting map with the design (ADR-0072)
  POST /api/designs/{id}/answer    "Would you use this plan? What's missing?" (ADR-0077)
  POST /api/event                  funnel step seen in the browser (counts only; see funnel.py)
  POST /api/sample                 start from the sample yard photo (no upload needed)
  POST /api/photos/{id}/area       suggest the area to redesign (Gemini segmentation; ADR-0018)
  GET  /api/unsubscribe            stop design follow-ups and update emails (link in each email)
  POST /api/plants/check           Project Pass: look up a plant that isn't on the list (ADR-0019)
  GET  /api/plants/extra           Project Pass: typed-in plants Grant has approved
  POST /api/designs/{id}/plants    Project Pass: swap or add plants in a finished design (a new version)
  GET  /api/home                   My home: the areas and the picked design for each (ADR-0020)
  POST /api/home/pick              star a design as its area's pick
  POST /api/home/later             hide the next-area card until the next pick

Guests (ADR-0017): visitors can make a first design before giving an email. Choosing
a photo (or the sample yard) starts a guest session: a GUEST#<id> record with the
same session cookie, 1 design a day, guests sharing a daily pool. Unsaved guest
records, photos and designs expire after 7 days. Giving an email "claims" them: the
sign-in link moves the designs to the account and keeps them 90 days.

Data lives in one DynamoDB table (single-table design):
  <sha256(email)>              user
  SESSION#<sha256(session)>    session, 7-day TTL
  PHOTO#<id>                   checked photo, 30-day TTL (the photo itself lives in S3)
  DESIGN#<id>                  design, 90-day TTL
  QUOTA#<day>#<user|ALL>       daily design counters, 2-day TTL
  QUOTA#<day>#FREE#ALL         designs today by people without a Pass, 2-day TTL
  QUOTA#<day>#CHECK#<user|ALL> daily photo-check counters, 2-day TTL
  ORDER#<id>                   Project Pass purchase (see passes.py)
  SHARE#<id>                   share link, same expiry as its design (see sharing.py)
  CHATLOG#<id>                 help chat conversation, 30-day TTL (see chat.py)
  GUEST#<id>                   guest (no email yet), 7-day TTL
  FOLLOWUP#<user>              design follow-up emails due (see followups.py)
  PLANT#x-<slug>               a typed-in plant checked by the text model: pending, approved or rejected
  PLANTQ#<slug of what was typed>  which PLANT# (or none) a typed name led to, so it's only asked once
  PLANTS#APPROVED              the approved typed-in plants, as the picker shows them
  HOME#<id>                    My home: areas, picks (see homes.py)

Error codes avoid 403/404: CloudFront replaces those with the site's 404 page.
"""
import base64
import hashlib
import io
import hmac
import json
import os
import re
import secrets
import time
import uuid
from decimal import Decimal
from pathlib import Path

from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

import emails
import estimate
import map_spots
import passes
import ai
import chat
import followups
import homes
import home_plan
import funnel
import options
import photo_check
import plan
import plants
import sharing
from common import client, email_id, json_response, log, now, redirect, sha256, table, today, viewer_ip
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
GUEST_PREFIX = "GUEST#"
GUEST_TTL = 7 * 24 * 3600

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
        "POST /api/designs/{id}/yard": save_yard,
        "POST /api/designs/{id}/answer": save_answer,
        "POST /api/event": browser_event,
        "POST /api/sample": start_sample,
        "POST /api/photos/{id}/area": suggest_area,
        "GET /api/unsubscribe": unsubscribe,
        "POST /api/plants/check": check_plant,
        "GET /api/plants/extra": extra_plants,
        "POST /api/designs/{id}/plants": change_plants,
        "GET /api/home": get_home,
        "POST /api/home/pick": pick_design,
        "POST /api/home/later": next_area_later,
        "GET /api/home/plan": whole_home_plan,
        "POST /api/home/quote": whole_home_quote,
        "POST /api/home/view": rename_view,
        "DELETE /api/designs/{id}": delete_design,
    }
    fn = routes.get(route)
    if not fn:
        return json_response(400, {"error": "Unknown request."})
    funnel.request_internal = _cookies(event).get("yv_internal") == "1"  # v24.3: the founder's own devices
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
    buying = form.get("next") == "pass"  # came from a Project Pass button: go on to checkout after the link
    guest = _optional_guest(event)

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
    if guest:
        # The sign-in link saves this guest's designs to the account (see _claim_guest).
        sets.append("claim_guest = :guest")
        values[":guest"] = guest["pk"]
    if buying:
        sets.append("login_next = :next")
        values[":next"] = "pass"
    try:
        table().update_item(
            Key={"pk": pk},
            UpdateExpression="SET " + ", ".join(sets) + ("" if buying else " REMOVE login_next"),
            ConditionExpression="attribute_not_exists(pk) OR sent_at < :cooldown",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues=values,
        )
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            log("signin_cooldown", id=pk[:12])
            if buying:
                _buy_after_sign_in(pk)  # the link already in their inbox now goes to checkout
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
    log("signin_sent", id=pk[:12], new=not existing, claim=bool(guest))
    funnel.count("signin_requested", pk)
    return json_response(200, {"ok": True, "message": CHECK_INBOX})


def _buy_after_sign_in(pk):
    """Point a link sent moments ago at checkout. Nothing changes if it was used already."""
    try:
        table().update_item(Key={"pk": pk}, UpdateExpression="SET login_next = :next",
                            ConditionExpression="attribute_exists(login_token_hash)",
                            ExpressionAttributeValues={":next": "pass"})
    except ClientError as err:
        if _code(err) != "ConditionalCheckFailedException":
            raise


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
            "last_login = :now REMOVE login_token_hash, login_expires, expires_at, claim_guest, login_next",
            ConditionExpression="login_token_hash = :h",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":verified": "verified", ":now": t, ":h": sha256(token)},
        )
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            return redirect("/verified.html?status=invalid")
        raise
    funnel.count("signed_in", pk)
    claimed = _claim_guest(user, user.get("claim_guest", "")) if user.get("claim_guest") else []
    session = secrets.token_urlsafe(32)
    table().put_item(Item={
        "pk": f"SESSION#{sha256(session)}", "user": pk, "created_at": t, "expires_at": t + SESSION_TTL,
    })
    log("signin_ok", id=pk[:12], claimed=len(claimed))
    if user.get("login_next") == "pass":  # the design page opens checkout from here
        target = f"/design.html#pass={claimed[-1]}" if claimed else "/design.html#pass"
    else:
        target = f"/design.html#d={claimed[-1]}" if claimed else "/design.html"
    return redirect(target, cookies=[_cookie(session, SESSION_TTL)])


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


def _session_user(event, allow_guest=False):
    session = _cookies(event).get(COOKIE)
    if not session or not TOKEN_RE.match(session):
        raise Unauthorized()
    item = table().get_item(Key={"pk": f"SESSION#{sha256(session)}"}).get("Item")
    if not item or int(item.get("expires_at", 0)) < now():
        raise Unauthorized()
    user = table().get_item(Key={"pk": item["user"]}).get("Item")
    if user and user.get("status") == "verified":
        return user
    if allow_guest and user and _is_guest(user) and int(user.get("expires_at", 0)) > now():
        return user
    raise Unauthorized()


def _require_user(event):
    """A signed-in account (email confirmed). Guests get 401."""
    return _session_user(event)


def _require_actor(event):
    """A signed-in account or a guest."""
    return _session_user(event, allow_guest=True)


def _is_guest(user):
    return bool(user) and user.get("status") == "guest"


def _optional_guest(event):
    try:
        user = _require_actor(event)
    except Unauthorized:
        return None
    return user if _is_guest(user) else None


def _actor_or_new_guest(event):
    """The signed-in user or guest; or a new guest session when there's none.
    Returns (user, cookies to set)."""
    try:
        return _require_actor(event), None
    except Unauthorized:
        pass
    if _body(event).get("agree") is not True:
        raise Unauthorized()  # the page shows the sign-in choice
    ip_key = sha256(viewer_ip(event) or "unknown")[:24]
    if not _increment(f"QUOTA#{today()}#GSTART#{ip_key}", int(os.environ.get("GUEST_STARTS_PER_IP", "8"))):
        raise BadRequest("Lots of new visitors from your network today. Please enter your email to continue.")
    t = now()
    guest = {
        "pk": GUEST_PREFIX + uuid.uuid4().hex, "status": "guest", "created_at": t, "expires_at": t + GUEST_TTL,
        "terms_text": TERMS_TEXT, "terms_at": t, "ip_key": ip_key,
    }
    table().put_item(Item=guest)
    session = secrets.token_urlsafe(32)
    table().put_item(Item={"pk": f"SESSION#{sha256(session)}", "user": guest["pk"], "created_at": t,
                           "expires_at": t + GUEST_TTL})
    funnel.count("guest_started", guest["pk"])
    log("guest_started", id=guest["pk"][6:18])
    return guest, [_cookie(session, GUEST_TTL)]


def _slug(user):
    """Short owner id used in S3 upload keys."""
    return ("g" + user["pk"][len(GUEST_PREFIX):][:15]) if _is_guest(user) else user["pk"][:16]


def _claim_guest(user, guest_pk):
    """Move a guest's designs and photos to this account. Returns the design ids moved."""
    guest = table().get_item(Key={"pk": guest_pk}).get("Item") if guest_pk.startswith(GUEST_PREFIX) else None
    if not guest or not _is_guest(guest):
        return []
    moved = []
    for design_id in list(guest.get("design_ids", [])):
        try:
            design = table().update_item(
                Key={"pk": f"DESIGN#{design_id}"},
                UpdateExpression="SET #o = :u, expires_at = created_at + :ttl REMOVE guest",
                ConditionExpression="#o = :g",
                ExpressionAttributeNames={"#o": "owner"},
                ExpressionAttributeValues={":u": user["pk"], ":g": guest_pk, ":ttl": DESIGN_TTL},
                ReturnValues="ALL_NEW",
            )["Attributes"]
        except ClientError as err:
            if _code(err) == "ConditionalCheckFailedException":
                continue
            raise
        moved.append(design_id)
        try:
            table().update_item(
                Key={"pk": f"PHOTO#{design.get('photo_id', '')}"},
                UpdateExpression="SET #o = :u, expires_at = created_at + :ttl",
                ConditionExpression="#o = :g",
                ExpressionAttributeNames={"#o": "owner"},
                ExpressionAttributeValues={":u": user["pk"], ":g": guest_pk, ":ttl": PHOTO_TTL},
            )
        except ClientError as err:
            if _code(err) != "ConditionalCheckFailedException":
                raise
    if moved:
        sets = "design_ids = list_append(if_not_exists(design_ids, :empty), :ids)"
        values = {":empty": [], ":ids": moved}
        if guest.get("last_prefs"):
            sets += ", last_prefs = if_not_exists(last_prefs, :p)"
            values[":p"] = guest["last_prefs"]
        table().update_item(Key={"pk": user["pk"]}, UpdateExpression="SET " + sets, ExpressionAttributeValues=values)
    # Today's guest design counts toward today's free designs ("2 more today").
    used = _quota_used(guest_pk)
    if used:
        table().update_item(Key={"pk": f"QUOTA#{today()}#{user['pk']}"},
                            UpdateExpression="ADD #c :n SET expires_at = :ttl",
                            ExpressionAttributeNames={"#c": "count"},
                            ExpressionAttributeValues={":n": used, ":ttl": now() + 2 * 86400})
    table().update_item(Key={"pk": guest_pk}, UpdateExpression="SET #s = :c, claimed_at = :now, expires_at = :gone",
                        ExpressionAttributeNames={"#s": "status"},
                        ExpressionAttributeValues={":c": "claimed", ":now": now(), ":gone": now() + 86400})
    funnel.count("guest_saved", user["pk"])
    log("guest_claimed", id=user["pk"][:12], designs=len(moved))
    try:
        fresh_user = table().get_item(Key={"pk": user["pk"]}).get("Item") or user
        homes.adopt(fresh_user, [d for d in (table().get_item(Key={"pk": f"DESIGN#{i}"}).get("Item") for i in moved) if d])
    except ClientError as err:
        log("home_adopt_error", code=_code(err))
    if moved:
        fresh = table().get_item(Key={"pk": user["pk"]}).get("Item") or user
        try:
            followups.start(fresh, moved[-1])
        except ClientError as err:
            log("followups_start_error", code=_code(err))
    return moved


# ---------------- account ----------------

def me(event):
    try:
        user = _require_actor(event)
    except Unauthorized:
        user = None
    if not user or _is_guest(user):
        return json_response(200, _guest_me(user))
    if funnel.request_internal and user["pk"] not in funnel.internal_pks():
        funnel.mark_internal(user["pk"])  # v24.3: this account's counts stay out from any device
    used = _quota_used(user["pk"])
    limit = _daily_limit(user)
    return json_response(200, {
        "email": user["email"],
        "guest": False,
        "designs": _recent_designs(user),
        "designs_left_today": max(0, limit - used),
        "daily_limit": limit,
        "designs_enabled": _designs_enabled(),
        "last_prefs": user.get("last_prefs"),
        "pass": passes.offer(user),
    })


def _guest_me(guest):
    """A visitor with no account: a guest session, or nothing yet."""
    limit = _daily_limit(guest or {"status": "guest"})
    used = _quota_used(guest["pk"]) if guest else 0
    pool_full = _quota_used(GUEST_PREFIX + "ALL") >= _guest_pool()
    return {
        "email": None,
        "guest": True,
        "guest_started": bool(guest),
        "designs": _recent_designs(guest) if guest else [],
        "designs_left_today": 0 if pool_full and used < limit else max(0, limit - used),
        "daily_limit": limit,
        "guest_pool_full": pool_full,
        "signed_in_daily_limit": int(os.environ.get("DAILY_DESIGNS_PER_USER", "3")),
        "designs_enabled": _designs_enabled(),
        "last_prefs": guest.get("last_prefs") if guest else None,
        "pass": passes.offer({}),
    }


def _recent_designs(user):
    ids = list(user.get("design_ids", []))[-10:][::-1]
    designs = []
    if ids:
        keys = [{"pk": f"DESIGN#{i}"} for i in ids]
        found = client("dynamodb").batch_get_item(RequestItems={
            os.environ["TABLE_NAME"]: {
                "Keys": [{"pk": {"S": k["pk"]}} for k in keys],
                "ProjectionExpression": "pk, #s, created_at, style_label, area_label, design_key, estimate, prefs, yard",
                "ExpressionAttributeNames": {"#s": "status"},
            }
        })["Responses"].get(os.environ["TABLE_NAME"], [])
        by_id = {f["pk"]["S"][7:]: f for f in found}
        for i in ids:
            f = by_id.get(i)
            if f:
                cost = _list_cost(f)
                done = f.get("status", {}).get("S") == "done"
                designs.append({
                    "id": i,
                    # v29.1: two designs of one day in one style read the same.
                    "thumb": _presign_get(f["design_key"]["S"]) if done and f.get("design_key", {}).get("S") else None,
                    "cost": [int(cost[k]) for k in ("low", "high")] if done and cost.get("low") is not None and cost.get("high") is not None else None,
                    "measured": bool(done and cost.get("measured")),       # the cost follows the tape (ADR-0076)
                    "status": f.get("status", {}).get("S"),
                    "created_at": int(f.get("created_at", {}).get("N", "0")),
                    "style": f.get("style_label", {}).get("S"),
                    "area": f.get("area_label", {}).get("S"),
                    "mapped": "yard" in f,       # measured for the planting map (ADR-0072)
                })
    return designs


def _list_cost(f):
    """The ballpark of a design read with the low-level client, following the tape when the yard was measured."""
    read = TypeDeserializer().deserialize
    return plan.costed({k: read(f[k]) for k in ("prefs", "estimate", "yard") if k in f})[1]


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
    user, cookies = _actor_or_new_guest(event)
    _check_can_design(user)
    key = f"uploads/{_slug(user)}/{uuid.uuid4().hex}.jpg"
    post = client("s3").generate_presigned_post(
        Bucket=os.environ["MEDIA_BUCKET"],
        Key=key,
        Fields={"Content-Type": "image/jpeg"},
        Conditions=[{"Content-Type": "image/jpeg"}, ["content-length-range", 1000, MAX_UPLOAD_BYTES]],
        ExpiresIn=300,
    )
    return json_response(200, {"url": post["url"], "fields": post["fields"], "key": key}, cookies=cookies)


def check_photo(event):
    user = _require_actor(event)
    form = _body(event)
    key = str(form.get("key", ""))
    if not re.fullmatch(rf"uploads/{_slug(user)}/[0-9a-f]{{32}}\.jpg", key):
        raise BadRequest("Please upload your photo again.")
    _count_photo_check(user, event)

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
    look = photo_check.look(photo)
    table().put_item(Item={
        "pk": f"PHOTO#{photo_id}", "owner": user["pk"], "clean_key": clean_key,
        "size": f"{width}x{height}", "check": result, "created_at": t,
        "expires_at": t + (GUEST_TTL if _is_guest(user) else PHOTO_TTL),
        **({"look": look} if look else {}),
    })
    log("photo_checked", photo=photo_id, verdict=result["verdict"], privacy=result["privacy"])
    funnel.count("photo_checked", user["pk"])
    if (result.get("prefill") or {}).get("shows_side_yard"):
        funnel.count("photo_two_areas")
    if result.get("not_home"):
        funnel.count("photo_not_home")
    if result.get("needs_area"):
        funnel.count("photo_needs_area")
    return json_response(200, {**result, "photoId": photo_id, "photoUrl": _presign_get(clean_key),
                               "view_guess": _view_guess(user, look)})


def _view_guess(user, look):
    """Which area and view a new photo looks like (ADR-0021), for the "Which view?" step."""
    if _is_guest(user) or not user.get("home_id") or not look:
        return None
    home = homes.get(user["home_id"])
    return homes.guess_view(home, look) if home and home.get("owner") == user["pk"] else None


def _count_photo_check(user, event):
    day = today()
    if _is_guest(user):
        mine = _within(f"QUOTA#{day}#CHECK#{user['pk']}", int(os.environ.get("DAILY_PHOTO_CHECKS_PER_GUEST", "5")))
        network = mine and _within(f"QUOTA#{day}#GCHECK#{sha256(viewer_ip(event) or 'unknown')[:24]}",
                                   int(os.environ.get("DAILY_GUEST_PHOTO_CHECKS_PER_IP", "12")))
        if not (mine and network):
            raise BadRequest("You've checked a lot of photos today. Enter your email to keep going, or try tomorrow.")
    elif not _within(f"QUOTA#{day}#CHECK#{user['pk']}", int(os.environ.get("DAILY_PHOTO_CHECKS_PER_USER", "15"))):
        raise BadRequest("You've checked a lot of photos today. Please try again tomorrow.")
    if not _within(f"QUOTA#{day}#CHECK#ALL", int(os.environ.get("DAILY_PHOTO_CHECKS_TOTAL", "300"))):
        raise BadRequest("You've checked a lot of photos today. Please try again tomorrow.")


SAMPLE_PHOTO = "samples/sample-yard.jpg"
SAMPLE_CHECK = "samples/sample-yard.json"


def start_sample(event):
    """The sample yard: a ready-checked photo, so visitors can try without their own."""
    user, cookies = _actor_or_new_guest(event)
    _check_can_design(user)
    bucket = os.environ["MEDIA_BUCKET"]
    s3 = client("s3")
    try:
        check = json.loads(s3.get_object(Bucket=bucket, Key=SAMPLE_CHECK)["Body"].read())
    except (ClientError, ValueError):
        log("sample_missing")
        raise BadRequest("The sample yard isn't available right now. Please use your own photo.")
    photo_id = uuid.uuid4().hex
    clean_key = f"clean/{photo_id}.jpg"
    s3.copy_object(Bucket=bucket, Key=clean_key, CopySource={"Bucket": bucket, "Key": SAMPLE_PHOTO},
                   ContentType="image/jpeg", MetadataDirective="REPLACE")
    t = now()
    table().put_item(Item={
        "pk": f"PHOTO#{photo_id}", "owner": user["pk"], "clean_key": clean_key, "size": check.pop("size", ""),
        "check": check, "sample": True, "created_at": t,
        "expires_at": t + (GUEST_TTL if _is_guest(user) else PHOTO_TTL),
    })
    funnel.count("sample_started", user["pk"])
    log("sample_started", photo=photo_id, guest=_is_guest(user))
    return json_response(200, {**check, "photoId": photo_id, "photoUrl": _presign_get(clean_key), "sample": True},
                         cookies=cookies)


AREA_FIELDS = ("route", "mask_key", "mask_view_key", "mask_coverage", "keep_mask_key", "replace_labels", "keep_labels",
               "walk_labels")


def _design_area(photo, form):
    """What the design may change (ADR-0018): the route, the marked area, and the
    plants to keep or replace. Returns the design's area fields, or None."""
    route = str(form.get("route") or ("mark" if form.get("mask") else "auto"))
    if route not in ("auto", "mark"):
        raise BadRequest("Please choose how to pick the area.")
    import area
    saved = photo.get("area") if photo.get("area") is not None else (photo.get("check") or {}).get("area_suggestion")
    _, plants = area.split(saved)
    walks = area.walks(saved)
    if (photo.get("check") or {}).get("needs_area"):
        plants, walks = [], []          # ADR-0071: what they highlighted changes, all of it, also where it is paved
    replace_ids = {str(i) for i in (form.get("replace") or []) if isinstance(i, str)}
    replaced = [p for p in plants if p["id"] in replace_ids]
    kept = [p for p in plants if p["id"] not in replace_ids]
    fields = {"route": route}
    if replaced:
        fields["replace_labels"] = [p["label"] for p in replaced]
    if kept:
        fields["keep_labels"] = [p["label"] for p in kept]
    if route == "auto" and not kept and not walks:
        return fields if replaced else None
    width, height = _photo_size(photo)
    # Kept plants, and the existing walks, landings and steps (v23.1), stay the photo's own pixels.
    keep_mask = area.from_polygons([p["points"] for p in kept], width, height) if kept else None
    if walks:
        from PIL import ImageChops
        paved = area.walk_mask([w["points"] for w in walks], width, height)
        keep_mask = paved if keep_mask is None else ImageChops.lighter(keep_mask, paved)
        fields["walk_labels"] = [w["label"] for w in walks]
    if route == "mark":
        if not form.get("mask"):
            raise BadRequest("Please mark at least one area to redesign.")
        fields.update(_store_mask(photo, form.get("mask"), add=[p["points"] for p in replaced], remove=keep_mask))
    if keep_mask is not None:
        png = area.to_png(keep_mask)
        key = f"clean/masks/{photo['pk'][6:]}-{hashlib.sha256(png).hexdigest()[:12]}-keep.png"
        client("s3").put_object(Bucket=os.environ["MEDIA_BUCKET"], Key=key, Body=png, ContentType="image/png")
        fields["keep_mask_key"] = key
    return fields


def _photo_size(photo):
    try:
        width, height = (int(v) for v in str(photo.get("size") or "").lower().split("x"))
        scale = min(1.0, 1024 / max(width, height))
        return max(32, round(width * scale)), max(32, round(height * scale))
    except ValueError:
        return 1024, 768


def _store_mask(photo, data, add=(), remove=None):
    """Save the marked area that came with a design (ADR-0018). Returns the design's mask fields."""
    try:
        import area  # Pillow: only loaded when a mask arrives
        mask, png, covered = area.decode_mask(data)
    except ValueError:
        raise BadRequest("We couldn't read the area you marked. Please mark it again.")
    if add or remove is not None:
        from PIL import ImageChops
        if add:
            mask = ImageChops.lighter(mask, area.from_polygons(add, mask.width, mask.height))
        if remove is not None:
            mask = ImageChops.subtract(mask, area.fit(remove, mask.size))
        png, covered = area.to_png(mask), area.coverage(mask)
    if covered < area.MIN_COVERAGE:
        raise BadRequest("Please mark at least one area to redesign.")
    bucket = os.environ["MEDIA_BUCKET"]
    stem = f"clean/masks/{photo['pk'][6:]}-{hashlib.sha256(png).hexdigest()[:12]}"
    s3 = client("s3")
    s3.put_object(Bucket=bucket, Key=f"{stem}.png", Body=png, ContentType="image/png")
    s3.put_object(Bucket=bucket, Key=f"{stem}-view.png", Body=area.display_png(mask), ContentType="image/png")
    return {"mask_key": f"{stem}.png", "mask_view_key": f"{stem}-view.png",
            "mask_coverage": Decimal(str(round(covered, 4)))}


AREA_VERSION = 5  # 2: outlines include the walks (v23.1); 3: and the doors the yard is measured from (v25.3); 4: cut at the lot line (v28.1); 5: the walk along the house (v29.5)


def suggest_area(event):
    """The automatic "mark the lawn and beds for me" (ADR-0018). Never fails hard:
    with no suggestion, the homeowner paints the area."""
    user = _require_actor(event)
    photo = _owned(event, user, "PHOTO", "Photo")
    saved = photo.get("area") if photo.get("area") is not None else (photo.get("check") or {}).get("area_suggestion")
    # Saved before plants (v17) or walks (v23.1) were asked for: ask again, once.
    stale = photo.get("area") is not None and (any("kind" not in item for item in saved)
                                               or int(photo.get("area_v") or 1) < AREA_VERSION)
    if saved is not None and not stale:
        return json_response(200, _suggestion(saved, photo))
    day = today()
    if not _within(f"QUOTA#{day}#AREA#{user['pk']}", int(os.environ.get("DAILY_AREA_SUGGESTIONS_PER_USER", "10"))) \
            or not _within(f"QUOTA#{day}#AREA#ALL", int(os.environ.get("DAILY_AREA_SUGGESTIONS_TOTAL", "300"))):
        return json_response(200, {"areas": [], "plants": [], "message": "Please paint the areas you want redesigned."})
    try:
        import area
        import gemini
        jpeg = client("s3").get_object(Bucket=os.environ["MEDIA_BUCKET"], Key=photo["clean_key"])["Body"].read()
        areas = area.trim_to_lot(area.clean_polygons(_outlines(photo, _shrink(jpeg), gemini)), *_photo_size(photo))
    except Exception as err:  # noqa: BLE001 - any failure falls back to painting by hand
        log("area_suggest_error", error=type(err).__name__, detail=str(err)[:200])
        return json_response(200, {"areas": [], "plants": [],
                                   "message": "We couldn't mark it automatically. Please paint the areas you want redesigned."})
    table().update_item(Key={"pk": photo["pk"]}, UpdateExpression="SET area = :a, area_v = :v",
                        ExpressionAttributeValues={":a": areas, ":v": AREA_VERSION})
    log("area_suggested", areas=len(areas))
    return json_response(200, _suggestion(areas, photo))


def _outlines(photo, jpeg, gemini):
    """Everything in the yard, and the walk to the front door on its own when the photo check saw one (v29.5): the long question left a
    narrow walk out, so nothing protected it. Both are asked at once, because the page waits."""
    fill = (photo.get("check") or {}).get("prefill") or {}
    named = any(re.search(r"\b(?:walk|walkway|path|steps)\b", str(k), re.IGNORECASE) for k in fill.get("keep_candidates") or [])
    if fill.get("area") != "front" or not (named or fill.get("entry_walk") in ("good", "narrow")):
        return gemini.segment_yard(jpeg)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        walk = pool.submit(gemini.segment_yard, jpeg, 20, gemini.WALK_PROMPT)
        found = gemini.segment_yard(jpeg)
        try:
            extra = [{**i, "kind": "walk"} for i in walk.result() if isinstance(i, dict)]
        except Exception as err:  # noqa: BLE001 - the rest of the outlines still help
            log("walk_outline_error", error=type(err).__name__)
            extra = []
    had = [i for i in found if isinstance(i, dict) and i.get("kind") == "walk"]
    log("walk_outline", found=len(extra), before=len(had))
    # The short question follows more of the walk: of an L-shaped one the long question gave only the part by the door.
    return extra + [i for i in found if i not in had] if extra else found


def _suggestion(saved, photo):
    import area
    areas, plants = area.split(saved)
    out = {"areas": areas, "plants": plants}
    fill = (photo.get("check") or {}).get("prefill") or {}
    if fill.get("area") == "front":
        size = area.sqft_range(saved, *_photo_size(photo), check=(fill.get("sqft_low"), fill.get("sqft_high")))
        if size:
            out["sqft"] = list(size)
    return out


def _shrink(jpeg, side=1024):
    from PIL import Image
    image = Image.open(io.BytesIO(jpeg)).convert("RGB")
    image.thumbnail((side, side))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()


def unsubscribe(event):
    params = event.get("queryStringParameters") or {}
    pk, token = params.get("id", ""), params.get("t", "")
    ok = bool(ID_RE.match(pk)) and followups.unsubscribe(pk, token)
    return redirect("/unsubscribed.html?status=" + ("ok" if ok else "invalid"))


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
    user = _require_actor(event)
    photo = _owned(event, user, "PHOTO", "Photo")
    return json_response(200, {**photo["check"], "photoId": photo["pk"][6:],
                               "photoUrl": _presign_get(photo["clean_key"]),
                               "view_guess": _view_guess(user, photo.get("look"))})


def _really_kept(photo, form, keep):
    """The keep list without a tree or shrub that the homeowner also chose to replace (v29.1)."""
    import area
    replaced = {str(i) for i in (form.get("replace") or []) if isinstance(i, str)}
    if not keep or not replaced:
        return keep
    saved = photo.get("area") if photo.get("area") is not None else (photo.get("check") or {}).get("area_suggestion")
    return area.kept_names(keep, area.split(saved)[1], replaced)


def create_design(event):
    user = _require_actor(event)
    form = _body(event, limit=MAX_DESIGN_BODY)
    photo_id = str(form.get("photoId", ""))
    if not DESIGN_ID_RE.match(photo_id):
        raise BadRequest("Please upload your photo again.")
    photo = table().get_item(Key={"pk": f"PHOTO#{photo_id}"}).get("Item")
    if not photo or photo.get("owner") != user["pk"]:
        raise BadRequest("Please upload your photo again.")
    highlight = bool(photo["check"].get("needs_area"))      # ADR-0071
    if highlight:
        if form.get("anyway") is not True or form.get("route") != "mark" or not form.get("mask"):
            raise BadRequest("Please highlight the area you want designed.")
        form["lawn"] = "no_lawn"       # everything they highlighted is new: no share of a lawn to keep, price or claim a rebate for
    try:
        prefs = validate_prefs(form, photo["check"].get("prefill", {}).get("keep_candidates", []))
    except InvalidPrefs as err:
        raise BadRequest(PREF_ERRORS.get(str(err), "Please check your choices."))
    if photo["check"].get("not_home"):      # ADR-0070: only after they were told that it may not look right
        if form.get("anyway") is not True:
            raise BadRequest("This photo doesn't look like a home yard. Please choose it again, then choose Continue anyway.")
        prefs["not_home"] = True
    if highlight:
        prefs["highlighted"] = True
    if form.get("plants"):
        if not _has_pass(user):
            raise BadRequest("Choosing your own plants comes with the Project Pass.")
        try:
            prefs["plants"] = plants.resolve(form["plants"], _typed_plant, prefs)
        except plants.PlantError as err:
            raise BadRequest(str(err))
    seen = (photo["check"].get("prefill") or {}).get("area")
    if prefs["area"] == "other" and seen in options.PHOTO_SHOWS:
        prefs["photo_area"] = seen  # a named area's path follows what the photo shows (v21.1)
    _check_can_design(user)
    _consume_quota(user, event)
    if _is_guest(user):
        funnel.count("guest_design", user["pk"])
    elif not user.get("design_ids"):
        funnel.count("first_design", user["pk"])
    if prefs.get("not_home"):
        funnel.count("not_home_design")
    if highlight:
        funnel.count("highlighted_design")
    marked = _design_area(photo, form)
    prefs["keep"] = _really_kept(photo, form, prefs["keep"])
    extra = _home_fields(user, prefs, form)
    design_id = _queue_design(user, photo, prefs, mask=marked, extra=extra)
    # Remember choices (except photo-specific ones) to pre-fill the next design.
    last = {k: v for k, v in prefs.items()
            if k not in ("keep", "labels", "sqft", "sqft_source", "area", "lawn", "sun", "plants", "photo_area", "not_home", "highlighted")}
    last["from_area"] = prefs["area"]  # a back yard doesn't inherit the front yard's turf or path (v19.1)
    table().update_item(Key={"pk": user["pk"]}, UpdateExpression="SET last_prefs = :p",
                        ExpressionAttributeValues={":p": last})
    return json_response(200, {"id": design_id})


PREF_ERRORS = {
    "sqft": "Size should be between 50 and 20,000 square feet.",
    "area": "Please choose front or back yard.",
    "style": "Please choose a style.",
    "budget": "Please choose a budget, or Not sure yet.",
    "keep": "Please check what you'd like to keep.",
    "area_label": "Please name this area, for example \"Pool area\".",
    "sideUse": "Please choose what this side yard is for.",
}


def create_variant(event):
    user = _require_actor(event)
    design = _owned(event, user, "DESIGN", "Design")
    if design["status"] not in ("done", "failed"):
        raise BadRequest("Please wait until this design is finished.")
    photo = table().get_item(Key={"pk": f"PHOTO#{design.get('photo_id', '')}"}).get("Item")
    if not photo:
        raise BadRequest("The original photo has expired. Please upload it again.")
    prefs, changes, fits = design["prefs"], [], True
    if _body(event).get("fitBudget") is True:
        fitted = estimate.fit_budget(prefs)
        if not fitted:
            raise BadRequest("This design already fits your budget.")
        prefs, changes, fits = fitted
        prefs = {**prefs, "budget_fit": True}
        prefs["labels"] = options.labels(prefs)
    _check_can_design(user)
    _consume_quota(user, event)
    marked = {k: design[k] for k in AREA_FIELDS if k in design} or None
    new_id = _queue_design(user, photo, prefs, variant_of=design["pk"][7:], mask=marked, extra=_same_area(design))
    if changes:
        log("budget_fit_variant", design=new_id, fits=fits, changes=len(changes))
    return json_response(200, {"id": new_id, "changes": changes, "fits": fits})


def _queue_design(user, photo, prefs, variant_of=None, mask=None, extra=None):
    design_id = uuid.uuid4().hex
    t = now()
    item = {
        "pk": f"DESIGN#{design_id}", "owner": user["pk"], "status": "queued",
        "photo_id": photo["pk"][6:], "clean_key": photo["clean_key"], "prefs": prefs,
        "photo_summary": photo["check"].get("summary", ""),
        "created_at": t, "expires_at": t + (GUEST_TTL if _is_guest(user) else DESIGN_TTL),
        "style_label": prefs["labels"]["style"], "area_label": prefs["labels"]["area"],
    }
    if _is_guest(user):
        item["guest"] = True
    if photo.get("look"):
        item["look"] = photo["look"]
    if variant_of:
        item["variant_of"] = variant_of
    if mask:
        item.update(mask)
    if extra:
        item.update(extra)
    if funnel.is_internal(user["pk"]):
        item["internal"] = True  # the worker's counts for it stay out too (v24.3)
    table().put_item(Item=item)
    table().update_item(Key={"pk": photo["pk"]}, UpdateExpression="SET used = :t",
                        ExpressionAttributeValues={":t": True})
    table().update_item(
        Key={"pk": user["pk"]},
        UpdateExpression="SET design_ids = list_append(if_not_exists(design_ids, :empty), :id)",
        ExpressionAttributeValues={":empty": [], ":id": [design_id]},
    )
    client("sqs").send_message(QueueUrl=os.environ["QUEUE_URL"], MessageBody=json.dumps({"id": design_id}))
    log("design_queued", design=design_id, style=prefs["style"], variant=bool(variant_of), marked=bool(mask),
        chosen_plants=len(prefs.get("plants") or []), edit=bool(extra and extra.get("edit_of")))
    return design_id


def get_design(event):
    user = _require_actor(event)
    design = _owned(event, user, "DESIGN", "Design")
    out = {
        "id": design["pk"][7:],
        "status": design["status"],
        "message": design.get("message"),
        "prefs": design["prefs"],
        "photo_id": design.get("photo_id"),
        "created_at": design["created_at"],
        "quote_requested": "quote_at" in design,
        "answer": {k: (design.get("answer") or {}).get(k) for k in ("use", "missing")} if design.get("answer") else None,
        "share": sharing.summary(design),
        "estimate_parts": _estimate_parts(design),
        "grass_sqft": _grass(design),
        "shopping_ready": bool(design.get("shopping")),
        "shareable": design["status"] == "done" and bool(design.get("before_key")),
        "guest": bool(design.get("guest")),
        "mask_url": _presign_get(design["mask_view_key"]) if design.get("mask_view_key") else None,
        "route": design.get("route"),
        "replace_labels": list(design.get("replace_labels") or []),
        "expires_at": int(design.get("expires_at", 0)),
        "chosen_plants": [{k: c.get(k) for k in ("id", "name", "botanical", "water", "warnings")}
                          for c in (design["prefs"].get("plants") or [])],
        "edit_of": design.get("edit_of"),
        "plant_changes": _plant_changes(design),
        "area_id": design.get("area_id"),
        "view_id": design.get("view_id") or (homes.FIRST if design.get("area_id") else None),
        "match": _match_summary(design["prefs"].get("match")),
    }
    if design["status"] == "done":
        if (event.get("queryStringParameters") or {}).get("seen") == "1":
            followups.opened(design)    # the page is in front of them: no "your design is ready" email (ADR-0039)
        out.update({
            "analysis": plan.public_analysis(design),
            "plant_preview": plan.preview(design),
            "rebate_status": plan.rebate_status(design),
            "estimate": _with_budget_fit(design),
            "quality": design.get("quality"),
            # Designs made since v6 have a matching "before" saved with them (same
            # size, lined up); older ones fall back to the uploaded photo.
            "before_url": _presign_get(design.get("before_key") or design["clean_key"]),
            "after_url": _presign_get(design["design_key"]),
            "image_size": design.get("image_size"),
        })
    return json_response(200, out)


def delete_design(event):
    """Delete a design the homeowner doesn't want (v21.2): its record, its images, its
    share link, its place in My home and in the account's list. The photo stays until it
    expires (other versions use it), and the day's design isn't given back."""
    user = _require_actor(event)
    design = _owned(event, user, "DESIGN", "Design")
    design_id = design["pk"][7:]
    if design["status"] in ("queued", "processing"):
        raise BadRequest("Please wait until this design is finished, then delete it.")
    if "quote_at" in design or _in_home_quote(user, design_id):
        raise BadRequest("Landscapers have this design from your quote request, so we keep it. "
                         "Email grant@yardviz.com if you'd like it removed.")
    try:
        table().delete_item(Key={"pk": design["pk"]},
                            ConditionExpression="#s IN (:d, :f, :r) AND attribute_not_exists(quote_at)",
                            ExpressionAttributeNames={"#s": "status"},
                            ExpressionAttributeValues={":d": "done", ":f": "failed", ":r": "rejected"})
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            raise BadRequest("This design just changed. Please reload the page.")
        raise
    if design.get("share_id"):
        table().delete_item(Key={"pk": f"SHARE#{design['share_id']}"})
    keys = [k for k in (design.get("design_key"), design.get("before_key")) if k and k.startswith("designs/")]
    if keys:
        client("s3").delete_objects(Bucket=os.environ["MEDIA_BUCKET"],
                                    Delete={"Objects": [{"Key": k} for k in keys], "Quiet": True})
    _drop_design_id(user, design_id)
    next_id, new_pick = None, False
    if design.get("home_id") and design.get("area_id") and design["home_id"] == user.get("home_id"):
        vid = design.get("view_id") or homes.FIRST
        home = homes.get(design["home_id"]) or {}
        view = homes.view_of((home.get("areas") or {}).get(design["area_id"]), vid)
        others = _view_designs(user, design["area_id"], vid, design_id)
        homes.forget(design["home_id"], design["area_id"], vid, design_id, others[0] if others else None)
        if view and view["pick"] == design_id:  # the pick moves to the newest other version
            next_id, new_pick = (others[0]["pk"][7:], True) if others else (None, False)
        elif view:
            next_id = view["pick"]  # show the view's pick
    funnel.count("design_deleted", user["pk"])
    log("design_deleted", design=design_id, status=design["status"], shared=bool(design.get("share_id")),
        new_pick=new_pick)
    return json_response(200, {"ok": True, "next": next_id, "new_pick": new_pick})


def _in_home_quote(user, design_id):
    home = homes.get(user.get("home_id")) if user.get("home_id") else None
    return bool(home and design_id in ((home.get("quote") or {}).get("designs") or []))


def _drop_design_id(user, design_id):
    """Take the id out of the account's list (a list item is removed by its index)."""
    for _ in range(2):
        ids = list((table().get_item(Key={"pk": user["pk"]}).get("Item") or {}).get("design_ids") or [])
        if design_id not in ids:
            return
        i = ids.index(design_id)
        try:
            table().update_item(Key={"pk": user["pk"]}, UpdateExpression=f"REMOVE design_ids[{i}]",
                                ConditionExpression=f"design_ids[{i}] = :id", ExpressionAttributeValues={":id": design_id})
            return
        except ClientError as err:
            if _code(err) != "ConditionalCheckFailedException":
                raise


def _view_designs(user, aid, vid, skip):
    """The account's other finished designs of this view, newest first."""
    ids = [i for i in (user.get("design_ids") or []) if i != skip][-100:]
    if not ids:
        return []
    name = table().name
    got = table().meta.client.batch_get_item(RequestItems={name: {
        "Keys": [{"pk": f"DESIGN#{i}"} for i in ids],
        "ProjectionExpression": "pk, #o, #s, area_id, view_id, created_at, look",
        "ExpressionAttributeNames": {"#o": "owner", "#s": "status"}}})
    found = [d for d in got.get("Responses", {}).get(name, [])
             if d.get("owner") == user["pk"] and d.get("status") == "done" and d.get("area_id") == aid
             and (d.get("view_id") or homes.FIRST) == vid]
    return sorted(found, key=lambda d: int(d.get("created_at", 0)), reverse=True)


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
    prefs, cost = plan.costed(design)
    try:
        return estimate.parts(prefs, cost or None) if design.get("status") == "done" else []
    except (KeyError, ValueError, TypeError):
        return []


def _grass(design):
    try:
        return estimate.grass_sqft(plan.costed(design)[0])
    except (KeyError, ValueError, TypeError):
        return 0


def _with_map_spots(design, user):
    """The design with the places of its plants in the picture (ADR-0062), looked up once when the homeowner has typed measurements."""
    names = plan._names(design)
    if not plan.is_front(design.get("prefs") or {}) or not names or map_spots.saved(design) or not design.get("image_size"):
        return design
    if not plan.has_list(design):
        return design              # the list is made in this same request: one model at a time, the page waits
    day = today()
    if not _within(f"QUOTA#{day}#MAP#{user['pk']}", int(os.environ.get("DAILY_MAP_LOOKS_PER_USER", "10"))) \
            or not _within(f"QUOTA#{day}#MAP#ALL", int(os.environ.get("DAILY_MAP_LOOKS_TOTAL", "100"))):
        return design
    return map_spots.look(design, names, _shrink)


def design_plan(event):
    user = _require_actor(event)
    design = _owned(event, user, "DESIGN", "Design")
    if design.get("status") != "done":
        raise BadRequest("Please wait until this design is finished.")
    if not passes.active_until(user):
        return json_response(402, {"error": "The printable plan, shopping list and rebate pack come with the Project Pass.",
                                   "needsPass": True})
    try:
        query = event.get("queryStringParameters") or {}
        beds, fit = plan.measured_beds(query.get("beds")), plan.fitted(query.get("fit"))
        # With `fit` the page asks again for the same plan: the picture was looked at the first time.
        if beds and fit and beds == plan.tape(design)[0]:
            _keep_fit(design, query["fit"])
        return json_response(200, plan.full_plan(_with_map_spots(design, user) if beds and not fit else design, beds, fit))
    except Exception as err:  # noqa: BLE001 - model or data trouble: say so, don't 500
        log("plan_error", design=design["pk"][7:], error=type(err).__name__)
        raise BadRequest("We couldn't build the shopping list just now. Please try again in a minute.")


def _keep_fit(design, fit):
    """How many plants had room on the map, kept with the measurements: the design page, the whole-home plan and quote requests can't draw the map,
    and would otherwise count more plants than the plan does (ADR-0076). New measurements replace it."""
    yard = design["yard"]
    if yard.get("fit") == fit:
        return
    try:
        table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET yard.fit = :f", ConditionExpression="yard.#at = :at",
                            ExpressionAttributeNames={"#at": "at"}, ExpressionAttributeValues={":f": fit, ":at": yard["at"]})
    except ClientError as err:
        log("map_fit_not_kept", design=design["pk"][7:15], code=_code(err))


def save_yard(event):
    """The planting map's measurements, kept with the design so a phone in the yard has the same map (ADR-0072)."""
    user = _require_pass(event, "The planting map")
    design = _owned(event, user, "DESIGN", "Design")
    if design.get("status") != "done" or not plan.is_front(design.get("prefs") or {}):
        raise BadRequest("The planting map works for finished front yard designs.")
    funnel_first = not design.get("yard")
    try:
        yard = plan.clean_yard(_body(event))
    except (ValueError, TypeError):
        raise BadRequest("Check the measurements and try again.")
    if int((design.get("yard") or {}).get("at", 0)) <= yard["at"]:      # an older copy from another browser never wins
        table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET yard = :y", ExpressionAttributeValues={":y": _to_dynamo(yard)})
    if funnel_first:
        funnel.count("yard_measured", user["pk"])
    return json_response(200, {"ok": True})


def save_answer(event):
    """"Would you use this plan? What's missing?", kept with the design and deleted with it (ADR-0077)."""
    user = _require_actor(event)
    design = _owned(event, user, "DESIGN", "Design")
    form = _body(event)
    use, missing = form.get("use"), form.get("missing") or ""
    if design["status"] != "done":
        raise BadRequest("Please wait until this design is finished.")
    if use not in ANSWERS or not isinstance(missing, str):
        raise BadRequest("Pick Yes, Maybe or No first.")
    missing = " ".join(missing.split())[:ANSWER_CHARS]
    try:
        table().update_item(Key={"pk": design["pk"]}, UpdateExpression="SET #a = :a", ConditionExpression="attribute_exists(pk)",
                            ExpressionAttributeNames={"#a": "answer"}, ExpressionAttributeValues={":a": {"use": use, "missing": missing, "at": now()}})
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":      # deleted in another tab
            raise BadRequest("Design not found.")
        raise
    if not design.get("answer") and not funnel.is_internal(user["pk"]):
        funnel.count(f"answer_{use}")       # once a design: a changed answer isn't a second one
    log("answer_saved", design=design["pk"][7:], use=use, wrote=bool(missing))      # never the words
    return json_response(200, {"ok": True})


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
    request, chosen = _quote_form(user, _body(event))
    t = now()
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
    failed = _send_quote(chosen, request, user,
                         lambda to, partner_name: emails.quote_request(to, partner_name, request, {**design, "estimate": plan.costed(design)[1]}, before, after,
                                                                       reply_to=user["email"]))
    log("quote_requested", design=design["pk"][7:], partners=len(chosen), match_me=request["match_me"], failed=failed)
    funnel.count("quote_requested", user["pk"])
    return json_response(200, {"ok": True})


def _send_quote(chosen, request, user, send):
    """Send to each landscaper picked and to YardViz, then confirm to the homeowner. Returns failures."""
    recipients = [(p["email"], p["name"]) for p in chosen]
    recipients.append((os.environ["NOTIFY_EMAIL"], ""))  # YardViz always gets a copy
    failed = 0
    for to, partner_name in recipients:
        try:
            send(to, partner_name)
        except ClientError as err:
            failed += 1
            log("quote_email_error", code=_code(err))
    try:
        emails.quote_confirmation(user["email"], request["name"], request["partner_names"], request["match_me"],
                                  joined=bool(_load_partners()))
    except ClientError as err:
        log("quote_confirm_error", code=_code(err))
    return failed


def _quote_form(user, form, what="this design"):
    """The quote request form, checked: (request to store, partners chosen)."""
    name = " ".join(str(form.get("name", "")).split())[:80]
    phone = str(form.get("phone", "")).strip()[:20]
    zip_code = str(form.get("zip", "")).strip()
    timeline = str(form.get("timeline", "")).strip()[:40]
    if timeline not in QUOTE_TIMELINES:  # v24.1: chosen by the homeowner, never a preset
        raise BadRequest("Please choose when you'd like to start.")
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
    chosen = [partners[p] for p in partner_ids]
    photos = "photos, these designs" if what == "these designs" else "photo, design"
    return {
        "name": name, "email": user["email"], "phone": phone, "zip": zip_code,
        "timeline": timeline, "notes": notes, "partner_ids": partner_ids,
        "partner_names": ", ".join(p["name"] for p in chosen), "match_me": match_me,
        "consent_text": f"Share my {photos} and contact details with the landscapers I picked "
                        "(and, if I asked, with up to three licensed landscapers YardViz matches me with).",
    }, chosen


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


def _guest_pool():
    return int(os.environ.get("DAILY_GUEST_DESIGNS_TOTAL", "10"))


def _daily_limit(user):
    """Designs a user may start today: the free limit, or more with an active Project Pass."""
    if _is_guest(user):
        return int(os.environ.get("DAILY_DESIGNS_PER_GUEST", "1"))
    free = int(os.environ.get("DAILY_DESIGNS_PER_USER", "3"))
    if not passes.active_until(user):
        return free
    left = passes.designs_left(user)
    if left is None:  # a Pass bought before totals (v24.3): as sold
        return max(free, passes.designs_per_day())
    # Up to the daily maximum while the Pass has designs left; the free limit always.
    return max(free, min(passes.designs_per_day(), _quota_used(user["pk"]) + left))


def _limit_message(user, limit):
    if _is_guest(user):
        more = int(os.environ.get("DAILY_DESIGNS_PER_USER", "3")) - limit
        return f"That's today's free trial design. Save it with your email to get {more} more today."
    if passes.active_until(user) and passes.designs_left(user) == 0:
        return (f"You've used all {passes.total_designs()} designs on your Project Pass, and today's {limit} free "
                "designs. Come back tomorrow for more free designs.")
    if not passes.active_until(user) and passes.payment_link():
        return (f"You've used today's {limit} free designs. Come back tomorrow, or get the "
                f"Project Pass for up to {passes.total_designs()} designs over {passes.days()} days.")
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


def _consume_quota(user, event=None):
    """Count this design against the site-wide cap first, then the part of it that isn't kept for
    Pass buyers (everyone else, ADR-0037), the guests' pool and the guest's network (guests only),
    then the user's own limit. Undo on failure."""
    user_pk = user["pk"]
    user_limit = _daily_limit(user)
    total_limit = int(os.environ.get("DAILY_DESIGNS_TOTAL", "20"))
    day = today()
    taken = []

    def take(pk, limit, message):
        if not _increment(pk, limit):
            for done in taken:
                _decrement(done)
            raise BadRequest(message)
        taken.append(pk)

    if not _increment(f"QUOTA#{day}#ALL", total_limit):
        log("global_cap_reached", day=day)
        raise BadRequest("We've hit today's limit for new designs. Please try again tomorrow.")
    taken.append(f"QUOTA#{day}#ALL")
    kept = int(os.environ.get("DAILY_DESIGNS_KEPT_FOR_PASS", "0"))
    if kept and not _on_pass(user):
        take(f"QUOTA#{day}#FREE#ALL", max(0, total_limit - kept),
             "We've hit today's limit for new free designs. Please try again tomorrow.")
    if _is_guest(user):
        take(f"QUOTA#{day}#{GUEST_PREFIX}ALL", _guest_pool(),
             "Today's free trial designs are all taken. Enter your email to design now, or come back tomorrow.")
        take(f"QUOTA#{day}#GIP#{sha256(viewer_ip(event or {}) or 'unknown')[:24]}",
             int(os.environ.get("DAILY_GUEST_DESIGNS_PER_IP", "2")),
             "Free trial designs from your network are used up today. Enter your email to keep designing.")
    take(f"QUOTA#{day}#{user_pk}", user_limit, _limit_message(user, user_limit))
    if not _is_guest(user):
        passes.use_design(user)  # v24.3: one design off a Pass that has a total


def _on_pass(user):
    """True while the user's Project Pass is active and has designs left. After that their designs are free ones."""
    return bool(not _is_guest(user) and passes.active_until(user) and passes.designs_left(user) != 0)


def _increment(pk, limit):
    if limit <= 0:
        return False          # the first count of a day has nothing to compare with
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


# ---------------- choosing plants (ADR-0019) ----------------

PLANT_TEXT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 '’.,×()&-]{1,59}$")
MAX_SWAPS = 4
ANSWERS, ANSWER_CHARS = ("yes", "maybe", "no"), 300


def _has_pass(user):
    return bool(user) and not _is_guest(user) and bool(passes.active_until(user))


def _require_pass(event, what):
    user = _require_user(event)
    if not _has_pass(user):
        raise BadRequest(f"{what} comes with the Project Pass.")
    return user


def _typed_plant(pid):
    """A typed-in plant saved by check_plant, or None if unknown or rejected."""
    item = table().get_item(Key={"pk": f"PLANT#{pid}"}).get("Item")
    if not item or item.get("status") == "rejected":
        return None
    plant = _from_dynamo(item["plant"])
    plant["source"] = "approved" if item.get("status") == "approved" else "ai"
    return plant


def _from_dynamo(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    return value


def _to_dynamo(value):
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_to_dynamo(v) for v in value]
    return value


def check_plant(event):
    """Look up a plant the homeowner typed. Listed plants and names asked before cost
    nothing; anything new is checked once by the text model and saved for everyone."""
    user = _require_pass(event, "Checking your own plants")
    text = " ".join(str(_body(event).get("name", "")).split())[:60]
    if not PLANT_TEXT_RE.match(text):
        raise BadRequest("Please type a plant name, like \"Japanese maple\".")
    listed = plants.find(text)
    if listed:
        return json_response(200, {"plant": plants.public(listed), "listed": True})
    asked_key = {"pk": f"PLANTQ#{plants.slug(text)}"}
    asked = table().get_item(Key=asked_key).get("Item")
    if asked:
        return _plant_answer(asked.get("plant_id"))
    day = today()
    per_user = int(os.environ.get("DAILY_PLANT_CHECKS_PER_USER", "20"))
    total = int(os.environ.get("DAILY_PLANT_CHECKS_TOTAL", "200"))
    mine, everyone = f"QUOTA#{day}#PLANTCHECK#{user['pk']}", f"QUOTA#{day}#PLANTCHECK#ALL"
    if not _increment(everyone, total):
        raise BadRequest("Plant lookups are busy today. Please pick from the list, or try again tomorrow.")
    if not _increment(mine, per_user):
        _decrement(everyone)
        raise BadRequest(f"You've looked up {per_user} new plants today. Please pick from the list, or try again "
                         "tomorrow.")
    try:
        found = plants.check_typed(text, ai.ask_json)
    except (ValueError, KeyError, ClientError) as err:
        _decrement(everyone)
        _decrement(mine)
        log("plant_check_failed", error=type(err).__name__)
        raise BadRequest("We couldn't look that up right now. Please try again in a minute.")
    ttl = now() + 90 * 86400
    if found is None:
        table().put_item(Item={**asked_key, "plant_id": "", "query": text, "expires_at": ttl})
        log("plant_check", result="unknown")
        return _plant_answer("")
    if found.get("source") == "list":
        table().put_item(Item={**asked_key, "plant_id": found["id"], "query": text, "expires_at": ttl})
        return json_response(200, {"plant": plants.public(found), "listed": True})
    try:
        table().put_item(
            Item={"pk": f"PLANT#{found['id']}", "status": "pending", "plant": _to_dynamo(found),
                  "query": text, "created_at": now()},
            ConditionExpression="attribute_not_exists(pk)",
        )
        log("plant_check", result="new", plant=found["id"])
    except ClientError as err:
        if _code(err) != "ConditionalCheckFailedException":
            raise
    table().put_item(Item={**asked_key, "plant_id": found["id"], "query": text, "expires_at": ttl})
    return _plant_answer(found["id"])


def _plant_answer(plant_id):
    plant = (plants.by_id().get(plant_id) if plant_id and not plant_id.startswith("x-")
             else _typed_plant(plant_id) if plant_id else None)
    if plant is None:
        return json_response(200, {"plant": None, "message": "We couldn't tell which plant that is. Try its full "
                                                             "name, or its botanical name from the plant tag."})
    if plant.get("source") == "list":
        return json_response(200, {"plant": plants.public(plant), "listed": True})
    return json_response(200, {"plant": plants.typed_public(plant), "listed": False})


def extra_plants(event):
    _require_pass(event, "Choosing your own plants")
    item = table().get_item(Key={"pk": "PLANTS#APPROVED"}).get("Item") or {}
    return json_response(200, {"plants": _from_dynamo(item.get("plants") or [])})


def change_plants(event):
    """Swap or add plants in a finished design: a new version made by editing the
    design image itself, so everything else stays as it was (ADR-0019)."""
    user = _require_pass(event, "Changing the plants")
    design = _owned(event, user, "DESIGN", "Design")
    if design["status"] != "done":
        raise BadRequest("Please wait until this design is finished.")
    photo = table().get_item(Key={"pk": f"PHOTO#{design.get('photo_id', '')}"}).get("Item")
    if not photo:
        raise BadRequest("The original photo has expired. Please upload it again.")
    form = _body(event)
    swaps_in, adds_in = form.get("swap") or [], form.get("add") or []
    if not isinstance(swaps_in, list) or not isinstance(adds_in, list):
        raise BadRequest("Please choose the plants again.")
    if not swaps_in and not adds_in:
        raise BadRequest("Choose a plant to swap or add first.")
    if len(swaps_in) > MAX_SWAPS or len(adds_in) > MAX_SWAPS:
        raise BadRequest(f"Change up to {MAX_SWAPS} plants and add up to {MAX_SWAPS} at a time.")
    in_design = {str(p.get("name", "")).lower(): p.get("name") for p in (design.get("analysis") or {}).get("plants") or []}
    prefs = design["prefs"]
    try:
        swaps = []
        for s in swaps_in:
            old = in_design.get(str((s or {}).get("from", "")).lower()) if isinstance(s, dict) else None
            if not old:
                raise BadRequest("One of the plants you swapped isn't in this design. Please reload the page.")
            swaps.append({"from": old, "to": plants.resolve([s.get("to")], _typed_plant, prefs)[0]})
        adds = plants.resolve(adds_in, _typed_plant, prefs)
    except plants.PlantError as err:
        raise BadRequest(str(err))
    if len({s["from"] for s in swaps}) != len(swaps):
        raise BadRequest("Swap each plant only once.")
    _check_can_design(user)
    _consume_quota(user, event)
    swapped = {s["from"].lower() for s in swaps}
    chosen = [c for c in (prefs.get("plants") or []) if c["name"].lower() not in swapped]
    for c in [s["to"] for s in swaps] + adds:
        if all(c["id"] != x["id"] for x in chosen):
            chosen.append(c)
    new_prefs = {**prefs, "plants": chosen[-plants.MAX_CHOSEN:]}
    marked = {k: design[k] for k in AREA_FIELDS if k in design} or None
    new_id = _queue_design(user, photo, new_prefs, variant_of=design["pk"][7:], mask=marked,
                           extra={"edit_of": design["pk"][7:], "plant_swaps": swaps, "plant_adds": adds,
                                  **_same_area(design)})
    funnel.count("plant_change", user["pk"])
    return json_response(200, {"id": new_id})


QUOTE_TIMELINES = ("Within 1 month", "1-3 months", "3-6 months", "Just exploring")


def _with_budget_fit(design):
    """The estimate with v24's budget comparison, worked out again for designs made before it."""
    est = plan.costed(design)[1] or design.get("estimate")
    if not est or "budget_gap_min" in est:
        return est
    import estimate
    budget = (design.get("prefs") or {}).get("budget", "not_sure")
    return {**est, **estimate.budget_fit(int(est.get("low", 0)), int(est.get("high", 0)), budget)}


def _match_summary(match):
    if not match:
        return None
    out = {k: match[k] for k in ("area", "label")}
    if match.get("within"):
        out.update(within=True, view=match.get("view"), view_label=match.get("view_label", ""))
    return out


def _plant_changes(design):
    """'California poppy → Hummingbird sage', 'Added Deer grass', for the result page."""
    out = [f"{s['from']} → {s['to']['name']}" for s in design.get("plant_swaps") or []]
    out += [f"Added {a['name']}" for a in design.get("plant_adds") or []]
    return out


# ---------------- My home (ADR-0020) ----------------

def _home_fields(user, prefs, form):
    """Which home, area and view a new design belongs to, and what it matches.
    Guests have no home yet; their designs join one when they save (homes.adopt)."""
    match = form.get("match")
    if _is_guest(user):
        if match:
            raise BadRequest("Save your trial design first to match another area.")
        return None
    if prefs.get("not_home"):
        return None                 # ADR-0070: a workplace isn't part of My home
    home_id = homes.ensure(user)
    aid = homes.area_id(prefs)
    home = homes.get(home_id) or {}
    areas = home.get("areas", {})
    if aid not in areas and len(areas) >= homes.MAX_AREAS:
        raise BadRequest(f"My home holds up to {homes.MAX_AREAS} areas.")
    vid, view_label = _view_choice(areas.get(aid), form)
    if match:
        found = _match_for(areas, aid, vid, str(match), str(form.get("matchView") or ""))
        if _style_of(found["design"]) in (None, prefs["style"]):
            prefs["match"] = found
            funnel.count("match_used", user["pk"])
        else:
            # v23.1: matching copies the other design's plants and materials, which pulled every style
            # toward the first one. A different style means a fresh design.
            log("match_skipped", reason="different_style")
    homes.add_version(home_id, aid, homes.label_for(prefs), vid, view_label)
    first = areas.get(aid)
    first_label = _view_label(form.get("firstViewLabel"))
    if vid != homes.FIRST and first and not first.get("view_label") and len(first_label) >= 2:
        homes.name_first_view(home_id, aid, first_label)
    if prefs["area"] == "other" and str(form.get("connectsTo")) in homes.CONNECT_CHOICES:
        homes.set_connects(home_id, aid, homes.CONNECT_CHOICES[str(form["connectsTo"])])
    if first and not homes.view_of(first, vid):
        funnel.count("view_added", user["pk"])
    return {"home_id": home_id, "area_id": aid, "view_id": vid}


def _view_label(value):
    return " ".join(str(value or "").split())[:40]


def _view_choice(area, form):
    """The view of an area this photo shows (ADR-0021): an existing view, or a new
    one the homeowner names. A new area's first photo is its first view, and so is
    any request that doesn't say (pages cached from before views)."""
    choice = str(form.get("view") or "")
    if not area:
        return homes.FIRST, ""
    if choice == "new":
        label = _view_label(form.get("viewLabel"))
        if len(label) < 2:
            raise BadRequest("Please name this view, for example \"Right of the driveway\".")
        same = next((v for v in homes.views_of(area) if v["label"].lower() == label.lower()), None)
        if same:
            return same["id"], ""
        if len(homes.views_of(area)) >= homes.MAX_VIEWS:
            raise BadRequest(f"An area holds up to {homes.MAX_VIEWS} views. Choose one of them for this photo.")
        return homes.new_view_id(area), label
    return (choice, "") if homes.VIEW_RE.match(choice) and homes.view_of(area, choice) else (homes.FIRST, "")


def _match_for(areas, aid, vid, match, match_view):
    """What the planner and Gemini should match: another view of this area (one
    garden), or a connected area's main pick (ADR-0020)."""
    source = areas.get(match)
    if match == aid:
        views = [v for v in homes.views_of(source) if v["pick"] and v["id"] != vid]
        chosen = next((v for v in views if v["id"] == match_view), views[0] if views else None)
        if not chosen:
            raise BadRequest("Your other view has no design yet. Turn off matching, or design it first.")
        return {"area": aid, "label": source.get("label", ""), "design": chosen["pick"], "within": True,
                "view": chosen["id"], "view_label": chosen["label"]}
    main = homes.main_view(source) if source else None
    if not main:
        raise BadRequest("The area to match has no design yet. Turn off matching, or design it first.")
    return {"area": match, "label": source.get("label", ""), "design": main["pick"]}


def _style_of(design_id):
    """The style of a design to match, or None if it can't be read (then matching goes ahead)."""
    item = table().get_item(Key={"pk": f"DESIGN#{design_id}"}).get("Item") or {}
    return (item.get("prefs") or {}).get("style")


def _same_area(design):
    if not design.get("home_id") or not design.get("area_id"):
        return {}
    vid = design.get("view_id") or homes.FIRST
    homes.add_version(design["home_id"], design["area_id"], design["prefs"]["labels"]["area"], vid)
    return {"home_id": design["home_id"], "area_id": design["area_id"], "view_id": vid}


def _home_and_picks(user):
    """The account's home and its picked designs (design id -> item), or (None, {})."""
    if _is_guest(user) or not user.get("home_id"):
        return None, {}
    home = homes.get(user["home_id"])
    if not home or home.get("owner") != user["pk"]:
        return None, {}
    ids = homes.pick_ids(home)
    picks = {}
    if ids:
        name = table().name
        got = table().meta.client.batch_get_item(RequestItems={name: {
            "Keys": [{"pk": f"DESIGN#{i}"} for i in ids[:100]]}})
        for item in got.get("Responses", {}).get(name, []):
            if item.get("owner") == user["pk"] and item.get("status") == "done":
                picks[item["pk"][7:]] = item
    return home, picks


def get_home(event):
    user = _require_actor(event)
    home, picks = _home_and_picks(user)
    return json_response(200, {"home": homes.public(home, picks, _presign_get)})


def pick_design(event):
    user = _require_user(event)
    design_id = str(_body(event).get("designId", ""))
    if not DESIGN_ID_RE.match(design_id):
        raise BadRequest("Please reload the page.")
    design = table().get_item(Key={"pk": f"DESIGN#{design_id}"}).get("Item")
    if not design or design.get("owner") != user["pk"]:
        raise BadRequest("Please reload the page.")
    if design.get("status") != "done" or not design.get("home_id") or design["home_id"] != user.get("home_id"):
        raise BadRequest("Only finished designs can be your pick.")
    vid = design.get("view_id") or homes.FIRST
    homes.set_pick(design["home_id"], design["area_id"], design_id, vid, design.get("look"))
    return json_response(200, {"ok": True, "area_id": design["area_id"], "view_id": vid})


QUOTE_AGAIN_DAYS = 30


def whole_home_plan(event):
    """Every area's picks in one plan (Project Pass, ADR-0021)."""
    user = _require_user(event)
    if not passes.active_until(user):
        return json_response(402, {"error": "The whole-home plan comes with the Project Pass.", "needsPass": True})
    home, picks = _home_and_picks(user)
    if not home or not picks:
        raise BadRequest("Pick a design for at least one area first.")
    home_plan.make_lists([d for d in picks.values() if not plan.has_list(d)])
    funnel.count("home_plan", user["pk"])
    return json_response(200, home_plan.build(home, picks, _presign_get))


def whole_home_quote(event):
    """One quote request for every picked view (Project Pass), at most once every 30 days."""
    user = _require_pass(event, "Whole-home quotes")
    home, picks = _home_and_picks(user)
    if not home or not picks:
        raise BadRequest("Pick a design for at least one area first.")
    request, chosen = _quote_form(user, _body(event), what="these designs")
    views, total = home_plan.quote_views(home, picks)
    t = now()
    try:
        table().update_item(
            Key={"pk": home["pk"]}, UpdateExpression="SET quote_at = :now, quote = :q",
            ConditionExpression="attribute_not_exists(quote_at) OR quote_at < :again",
            ExpressionAttributeValues={":now": t, ":q": {**request, "designs": [d["pk"][7:] for _, d in views]},
                                       ":again": t - QUOTE_AGAIN_DAYS * 86400},
        )
    except ClientError as err:
        if _code(err) == "ConditionalCheckFailedException":
            raise BadRequest("You asked for whole-home quotes in the last 30 days. Landscapers will contact you; "
                             "you can still ask for quotes on a single design.")
        raise
    bucket = os.environ["MEDIA_BUCKET"]
    s3 = client("s3")
    attachments, parts = [], []
    for n, (name, design) in enumerate(views, 1):
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "area"
        try:  # a photo past its lifecycle shouldn't stop the other areas' request
            before = s3.get_object(Bucket=bucket, Key=design.get("before_key") or design["clean_key"])["Body"].read()
            attachments.append((f"{n}-{slug}-photo.jpg", before, "jpeg"))
        except ClientError as err:
            log("home_quote_photo_missing", design=design["pk"][7:15], code=_code(err))
        try:
            after = s3.get_object(Bucket=bucket, Key=design["design_key"])["Body"].read()
            attachments.append((f"{n}-{slug}-design.jpg", after, "jpeg"))
        except ClientError as err:
            log("home_quote_photo_missing", design=design["pk"][7:15], code=_code(err))
        parts.append({"name": name, "design": {**design, "estimate": plan.costed(design)[1]}})
    failed = _send_quote(chosen, request, user,
                         lambda to, partner_name: emails.home_quote_request(to, partner_name, request, parts, total,
                                                                            attachments, reply_to=user["email"]))
    funnel.count("home_quote", user["pk"])
    log("home_quote_requested", home=home["pk"][5:13], views=len(views), partners=len(chosen),
        match_me=request["match_me"], failed=failed)
    return json_response(200, {"ok": True, "views": len(views), "of": total})


def rename_view(event):
    """Name or rename a view of an area ("Left of the driveway"), v21.1."""
    user = _require_user(event)
    form = _body(event)
    home = homes.get(user.get("home_id")) if user.get("home_id") else None
    area = ((home or {}).get("areas") or {}).get(str(form.get("area", ""))) if home and home.get("owner") == user["pk"] else None
    view = homes.view_of(area, str(form.get("view", ""))) if area else None
    if not view:
        raise BadRequest("Please reload the page.")
    label = _view_label(form.get("label"))
    if len(label) < 2:
        raise BadRequest("Please give the view a name, for example \"Left of the driveway\".")
    if any(v["id"] != view["id"] and v["label"].lower() == label.lower() for v in homes.views_of(area)):
        raise BadRequest("Another view of this area already has that name.")
    homes.rename_view(home["pk"][5:], str(form["area"]), view["id"], label)
    return json_response(200, {"ok": True, "label": label})


def next_area_later(event):
    user = _require_user(event)
    if user.get("home_id"):
        homes.later(user["home_id"])
    return json_response(200, {"ok": True})


# ---------------- helpers ----------------

MAX_BODY = 8192
MAX_DESIGN_BODY = 1_000_000  # a design request carries the marked area as a PNG (ADR-0018)


def _body(event, limit=MAX_BODY):
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    if len(body) > limit:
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
