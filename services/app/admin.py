"""YardViz admin API (ADR-0014). Separate Lambda, separate permissions.

Every route is behind an API Gateway JWT authorizer (Cognito admin user pool,
MFA required), so a request only reaches this code with a valid, unexpired
access token from that pool. This code checks the "admins" group as well.

Routes:
  GET  /api/admin/summary            counts for today / 7 / 30 days, a 14-day chart, recent designs
  GET  /api/admin/user?email=...     one homeowner: account, Pass, orders, designs, quotes, shares
  POST /api/admin/pass               {"email", "action": "grant"|"revoke", "days", "sendEmail"}
  POST /api/admin/share/remove       {"shareId"}: turn off a reported share link
  GET  /api/admin/chats              help chat conversations from the last 30 days
  GET  /api/admin/plants             typed-in plants checked by AI (ADR-0019), pending first
  POST /api/admin/plants             {"id", "action": "approve"|"reject"|"pending"}

Payments themselves live in Stripe; this shows YardViz's side of them.
The summary scans the table: fine at this size (a few thousand items).
Move to counters or an index before it reaches tens of thousands (ADR-0014).
"""
import json
import os
import re
import time

import chat
import funnel
import passes
import plants
import sharing
from common import client, email_id, json_response, log, now, table, today

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
ADMIN_GROUP = "admins"
DAY = 86400


class BadRequest(Exception):
    pass


def handler(event, context):
    routes = {
        "GET /api/admin/summary": summary,
        "GET /api/admin/user": user_detail,
        "POST /api/admin/pass": change_pass,
        "POST /api/admin/share/remove": remove_share,
        "GET /api/admin/chats": chats,
        "GET /api/admin/plants": typed_plants,
        "POST /api/admin/plants": review_plant,
    }
    admin = _admin(event)
    if not admin:
        # 401, not 403: CloudFront swaps 403s for the site's 404 page.
        return json_response(401, {"error": "Admins only. Please sign in again."})
    fn = routes.get(event.get("routeKey", ""))
    if not fn:
        return json_response(400, {"error": "Unknown request."})
    try:
        return fn(event, admin)
    except BadRequest as err:
        return json_response(400, {"error": str(err)})


def _admin(event):
    """The signed-in admin's id, if the token's groups include admins."""
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims") or {}
    groups = claims.get("cognito:groups", "")
    if isinstance(groups, str):  # HTTP API passes list claims as "[a b]"
        groups = groups.strip("[]").replace(",", " ").split()
    if ADMIN_GROUP not in groups:
        return None
    return claims.get("sub", "")[:12]


def _body(event):
    try:
        body = json.loads(event.get("body") or "{}")
    except ValueError:
        raise BadRequest("Bad request.")
    return body if isinstance(body, dict) else {}


def _scan(*attrs):
    """Every item, with only these attributes (each aliased: some are reserved words)."""
    names = {f"#a{i}": a for i, a in enumerate(attrs)}
    items, kwargs = [], {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names}
    while True:
        page = table().scan(**kwargs)
        items.extend(page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def _kind(pk):
    if "#" not in pk:
        return "USER"
    return pk.split("#", 1)[0]


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(int(ts) - 8 * 3600))


# ---------------- summary ----------------

def summary(event, admin):
    t = now()
    items = _scan("pk", "status", "email", "created_at", "verified_at", "paid_at", "quote_at", "share_id",
                  "pass_until", "owner", "style_label", "area_label", "message", "count", "expires_at", "answer")
    funnel_rows = {label: funnel.totals(items, days) for label, days in (("7d", 7), ("30d", 30))}
    users = {i["pk"]: i for i in items if _kind(i["pk"]) == "USER"}
    designs = [i for i in items if _kind(i["pk"]) == "DESIGN"]
    orders = [i for i in items if _kind(i["pk"]) == "ORDER" and i.get("status") == "paid"]
    shares = [i for i in items if _kind(i["pk"]) == "SHARE"]

    def count(rows, field, days):
        return sum(1 for r in rows if int(r.get(field, 0) or 0) > t - days * DAY)

    windows = {}
    for label, days in (("today", 1), ("7d", 7), ("30d", 30)):
        windows[label] = {
            "signups": count(users.values(), "verified_at", days),
            "designs": count(designs, "created_at", days),
            "failed": sum(1 for d in designs if d.get("status") == "failed" and int(d.get("created_at", 0)) > t - days * DAY),
            "shares": count(shares, "created_at", days),
            "quotes": count(designs, "quote_at", days),
            "passes": count(orders, "paid_at", days),
        }
    chart = []
    for back in range(13, -1, -1):
        day = _day(t - back * DAY)
        chart.append({
            "day": day,
            "designs": sum(1 for d in designs if _day(d.get("created_at", 0)) == day),
            "signups": sum(1 for u in users.values() if u.get("verified_at") and _day(u["verified_at"]) == day),
        })
    used_today = next((int(i.get("count", 0)) for i in items if i["pk"] == f"QUOTA#{today()}#ALL"), 0)
    recent = sorted(designs, key=lambda d: int(d.get("created_at", 0)), reverse=True)[:15]
    answered = sorted((d for d in designs if d.get("answer") and d.get("owner") not in funnel.internal_pks()),
                      key=lambda d: int(d["answer"].get("at", 0)), reverse=True)[:30]
    log("admin_summary", admin=admin)
    return json_response(200, {
        "windows": windows,
        "chart": chart,
        "totals": {
            "users": sum(1 for u in users.values() if u.get("status") == "verified"),
            "active_passes": sum(1 for u in users.values() if int(u.get("pass_until", 0) or 0) > t),
            "live_shares": sum(1 for s in shares if int(s.get("expires_at", t + 1)) > t),
        },
        "today": {"designs_used": used_today, "designs_cap": int(os.environ.get("DAILY_DESIGNS_TOTAL", "20"))},
        "funnel": {"steps": [{"name": n, "label": l} for n, l in funnel.STEPS],
                   "extras": [{"name": n, "label": l} for n, l in funnel.EXTRAS], **funnel_rows},
        "answers": [{"at": d["answer"].get("at"), "use": d["answer"].get("use"), "missing": d["answer"].get("missing"),
                     "style": d.get("style_label"), "area": d.get("area_label")} for d in answered],
        "recent": [{
            "id": d["pk"][7:], "created_at": d.get("created_at"), "status": d.get("status"),
            "style": d.get("style_label"), "area": d.get("area_label"), "message": d.get("message"),
            "email": users.get(d.get("owner"), {}).get("email") or _email_of(d.get("owner")),
            "shared": bool(d.get("share_id")), "quoted": "quote_at" in d,
        } for d in recent],
    })


def _email_of(user_pk):
    if not user_pk:
        return None
    item = table().get_item(Key={"pk": user_pk}, ProjectionExpression="email").get("Item")
    return item.get("email") if item else None


# ---------------- one homeowner ----------------

def _user_pk(value):
    email = str(value or "").strip()
    if not EMAIL_RE.match(email):
        raise BadRequest("Enter the homeowner's email address.")
    return email_id(email)


def user_detail(event, admin):
    user_pk = _user_pk((event.get("queryStringParameters") or {}).get("email"))
    user = table().get_item(Key={"pk": user_pk}).get("Item")
    if not user:
        raise BadRequest("No YardViz account with that email.")
    designs = _batch_get([f"DESIGN#{d}" for d in (user.get("design_ids") or [])][-50:])
    designs.sort(key=lambda d: int(d.get("created_at", 0)), reverse=True)
    order_items = [i for i in _scan("pk", "owner", "status", "created_at", "paid_at", "pass_until", "payment_ref")
                   if i["pk"].startswith("ORDER#") and i.get("owner") == user_pk]
    quota = table().get_item(Key={"pk": f"QUOTA#{today()}#{user_pk}"}).get("Item") or {}
    log("admin_user_viewed", admin=admin, id=user_pk[:12])
    return json_response(200, {
        "email": user["email"],
        "status": user.get("status"),
        "created_at": user.get("created_at"),
        "verified_at": user.get("verified_at"),
        "updates_opt_in": bool(user.get("updates_opt_in")),
        "designs_today": int(quota.get("count", 0)),
        "pass": {
            "until": int(user.get("pass_until", 0) or 0) or None,
            "active": int(user.get("pass_until", 0) or 0) > now(),
            "pending_at": user.get("pass_pending_at"),
        },
        "orders": sorted([{
            "id": o["pk"][6:], "status": o.get("status"), "created_at": o.get("created_at"),
            "paid_at": o.get("paid_at"), "pass_until": o.get("pass_until"), "payment_ref": o.get("payment_ref") or "",
        } for o in order_items], key=lambda o: int(o.get("created_at") or 0), reverse=True),
        "designs": [_design_row(d) for d in designs],
    })


def _batch_get(keys):
    out = []
    for start in range(0, len(keys), 100):
        chunk = keys[start:start + 100]
        request = {table().name: {"Keys": [{"pk": k} for k in chunk]}}
        while request:
            resp = table().meta.client.batch_get_item(RequestItems=request)
            out.extend(resp.get("Responses", {}).get(table().name, []))
            request = resp.get("UnprocessedKeys") or None
    return out


def _design_row(d):
    row = {
        "id": d["pk"][7:], "status": d.get("status"), "created_at": d.get("created_at"),
        "expires_at": d.get("expires_at"), "style": d.get("style_label"), "area": d.get("area_label"),
        "message": d.get("message"), "variant_of": d.get("variant_of"),
        "share": sharing.summary(d),
    }
    if d.get("status") == "done":
        row["after_url"] = _presign(d.get("design_key"))
        row["before_url"] = _presign(d.get("before_key") or d.get("clean_key"))
    quote = d.get("quote")
    if quote:
        row["quote"] = {"at": d.get("quote_at"), "partners": quote.get("partner_names") or "",
                        "match_me": bool(quote.get("match_me")), "name": quote.get("name"),
                        "phone": quote.get("phone"), "zip": quote.get("zip"),
                        "timeline": quote.get("timeline"), "notes": quote.get("notes")}
    return row


def _presign(key):
    if not key:
        return None
    return client("s3").generate_presigned_url(
        "get_object", Params={"Bucket": os.environ["MEDIA_BUCKET"], "Key": key}, ExpiresIn=900)


# ---------------- actions ----------------

def change_pass(event, admin):
    body = _body(event)
    user_pk = _user_pk(body.get("email"))
    action = body.get("action")
    try:
        if action == "grant":
            days = int(body.get("days") or passes.days())
            if not 1 <= days <= 365:
                raise BadRequest("Days must be between 1 and 365.")
            result = passes.grant(user_pk=user_pk, pass_days=days, payment_ref=f"admin:{admin}")
            if body.get("sendEmail") is True:
                passes.send_active_email(result)
            log("admin_pass_granted", admin=admin, id=user_pk[:12], days=days)
            return json_response(200, {"pass_until": result["pass_until"],
                                       "label": passes.date_label(result["pass_until"])})
        if action == "revoke":
            passes.revoke(user_pk)
            log("admin_pass_revoked", admin=admin, id=user_pk[:12])
            return json_response(200, {"pass_until": now()})
    except passes.PassError as err:
        raise BadRequest(str(err))
    raise BadRequest("Choose grant or revoke.")


def chats(event, admin):
    log("admin_chats_viewed", admin=admin)
    return json_response(200, {"chats": chat.recent()})


def remove_share(event, admin):
    share_id = str(_body(event).get("shareId", ""))
    if not sharing.valid_id(share_id):
        raise BadRequest("That isn't a share link id (12 letters and digits after /s/).")
    share = table().get_item(Key={"pk": f"SHARE#{share_id}"}).get("Item")
    if not share:
        raise BadRequest("That share link is already off.")
    design = table().get_item(Key={"pk": f"DESIGN#{share['design_id']}"}).get("Item")
    if design and design.get("share_id") == share_id:
        sharing.remove(design)
    else:
        table().delete_item(Key={"pk": f"SHARE#{share_id}"})
    log("admin_share_removed", admin=admin, share=share_id)
    return json_response(200, {"ok": True})



# ---------------- typed-in plants (ADR-0019) ----------------

PLANT_STATUSES = ("pending", "approved", "rejected")


def _plain(value):
    from decimal import Decimal
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _typed_rows():
    rows = []
    for item in _scan("pk", "status", "plant", "query", "created_at", "reviewed_at"):
        if not item["pk"].startswith("PLANT#"):
            continue
        plant = _plain(item.get("plant") or {})
        plant["source"] = "ai" if item.get("status") != "approved" else "approved"
        rows.append({"id": item["pk"][6:], "status": item.get("status", "pending"), "query": item.get("query", ""),
                     "created_at": int(item.get("created_at", 0)), "plant": plants.typed_public(plant),
                     "facts": {k: plant.get(k) for k in ("type", "sun", "height", "width", "leaf", "foliage", "bloom",
                                                         "fall", "water_ai", "pet", "invasive", "note")}})
    order = {s: i for i, s in enumerate(PLANT_STATUSES)}
    rows.sort(key=lambda r: (order.get(r["status"], 9), -r["created_at"]))
    return rows


def typed_plants(event, admin):
    return json_response(200, {"plants": _typed_rows()})


def review_plant(event, admin):
    body = _body(event)
    pid, action = str(body.get("id", ""))[:70], body.get("action")
    status = {"approve": "approved", "reject": "rejected", "pending": "pending"}.get(action)
    if not status or not pid.startswith("x-"):
        raise BadRequest("Choose approve, reject or pending for a typed-in plant.")
    if not table().get_item(Key={"pk": f"PLANT#{pid}"}).get("Item"):
        raise BadRequest("That plant isn't in the list any more.")
    table().update_item(Key={"pk": f"PLANT#{pid}"}, UpdateExpression="SET #s = :s, reviewed_at = :t",
                        ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": status, ":t": now()})
    # The picker reads one item with every approved plant (no scans on the public API).
    approved = [r["plant"] for r in _typed_rows() if r["status"] == "approved"]
    from decimal import Decimal
    table().update_item(Key={"pk": "PLANTS#APPROVED"}, UpdateExpression="SET plants = :p, updated_at = :t",
                        ExpressionAttributeValues={":p": json.loads(json.dumps(approved), parse_float=Decimal),
                                                   ":t": now()})
    log("admin_plant_reviewed", admin=admin, plant=pid, status=status)
    return json_response(200, {"ok": True, "status": status, "approved": len(approved)})
