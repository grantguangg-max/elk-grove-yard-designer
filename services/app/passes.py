"""Project Pass: a one-time payment that raises a homeowner's daily design limit.

How a purchase works (ADR-0012):
  1. The signed-in homeowner clicks "Get the Project Pass". start_checkout() saves an
     ORDER item and returns the Stripe Payment Link with the order id attached as
     client_reference_id (and their email locked in, so the receipt goes there).
  2. They pay on Stripe's page; Stripe sends them back to /pass.html.
  3. /pass.html sends Stripe's session id to POST /api/pass/confirm. confirm()
     asks Stripe for that session with YardViz's own restricted key, and only if
     Stripe says it's paid, complete, and for an order this user started, calls
     grant(). The page itself proves nothing; Stripe's answer does.
  4. If the key isn't set up, or Stripe can't confirm it yet, the user is marked
     "pending" (for the message only) and Grant turns the pass on with
     scripts/grant_pass.py, which also calls grant().

Data (same table as everything else):
  ORDER#<id>   owner, status "open" (7-day TTL) or "paid" (kept: paid_at,
               payment_ref, pass_until)
  user item    pass_until (epoch seconds), pass_orders (order ids),
               pass_pending_at (came back from checkout, not yet confirmed)

The Stripe Payment Link lives in the SSM parameter named by PASS_LINK_PARAM, so it
can move from test mode to live mode (or be switched off) without a deploy. While
the parameter is missing, empty or "off", the Pass isn't offered.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from botocore.exceptions import ClientError

import emails
from common import client, log, now, table

ORDER_RE = re.compile(r"^[0-9a-f]{32}$")
SESSION_RE = re.compile(r"^cs_(test|live)_[A-Za-z0-9]{10,240}$")
KEY_RE = re.compile(r"^(rk|sk)_(test|live)_[A-Za-z0-9]+$")
PENDING_SECONDS = 2 * 24 * 3600
STRIPE_API = "https://api.stripe.com/v1/checkout/sessions/"
OPEN_ORDER_TTL = 7 * 24 * 3600
LINK_PREFIX = "https://buy.stripe.com/"
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

_link = {"value": None, "checked": 0}
_stripe_key = {"value": None, "loaded": 0}


class PassError(Exception):
    pass


def days():
    return int(os.environ.get("PASS_DAYS", "30"))


def designs_per_day():
    return int(os.environ.get("PASS_DESIGNS_PER_DAY", "10"))


def total_designs():
    """Designs a new Pass includes over its days (v24.3). Passes bought earlier have no total."""
    return int(os.environ.get("PASS_TOTAL_DESIGNS", "60"))


def designs_left(user):
    """Designs left on an active Pass, or None for a Pass with no total (bought before v24.3)."""
    if not active_until(user) or user.get("pass_designs_left") is None:
        return None
    return max(0, int(user["pass_designs_left"]))


def use_design(user):
    """Take one design off an active Pass that has a total. Quietly does nothing at 0."""
    if designs_left(user) is None:
        return
    try:
        table().update_item(Key={"pk": user["pk"]}, UpdateExpression="ADD pass_designs_left :minus",
                            ConditionExpression="pass_designs_left > :zero",
                            ExpressionAttributeValues={":minus": -1, ":zero": 0})
    except ClientError as err:
        if err.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise


def price_label():
    return os.environ.get("PASS_PRICE_LABEL", "$29")


def active_until(user):
    """The pass end time if the user's pass is active, else 0."""
    until = int(user.get("pass_until", 0) or 0)
    return until if until > now() else 0


def date_label(epoch):
    """'January 15, 2027' in Pacific time (close enough: fixed UTC-8)."""
    t = time.gmtime(int(epoch) - 8 * 3600)
    return f"{MONTHS[t.tm_mon - 1]} {t.tm_mday}, {t.tm_year}"


def payment_link():
    """The Stripe Payment Link, or None when the Pass isn't on sale. Cached for 5 minutes."""
    if time.time() - _link["checked"] > 300:
        value = None
        name = os.environ.get("PASS_LINK_PARAM")
        if name:
            try:
                value = client("ssm").get_parameter(Name=name)["Parameter"]["Value"].strip()
            except ClientError as err:
                log("pass_link_error", code=err.response.get("Error", {}).get("Code", ""))
                value = None
        if value and not value.startswith(LINK_PREFIX):
            log("pass_link_off", starts=value[:24])
            value = None
        _link.update(value=value, checked=time.time())
    return _link["value"]


def pending(user):
    """Came back from checkout in the last 2 days, and the pass isn't on yet."""
    if active_until(user):
        return False
    return int(user.get("pass_pending_at", 0) or 0) > now() - PENDING_SECONDS


def offer(user):
    """What the design page needs to show the Pass."""
    until = active_until(user)
    return {
        "available": payment_link() is not None,
        "pending": pending(user),
        "active_until": until or None,
        "active_until_label": date_label(until) if until else None,
        "price": price_label(),
        "days": days(),
        "designs_per_day": designs_per_day(),
        "designs_total": total_designs(),
        "designs_left": designs_left(user),
    }


def start_checkout(user):
    """Save an open order and return the Payment Link URL for it (None if not on sale)."""
    link = payment_link()
    if not link:
        return None
    order_id = uuid.uuid4().hex
    t = now()
    table().put_item(Item={
        "pk": f"ORDER#{order_id}", "owner": user["pk"], "status": "open",
        "created_at": t, "expires_at": t + OPEN_ORDER_TTL,
    })
    query = urllib.parse.urlencode({"client_reference_id": order_id, "locked_prefilled_email": user["email"]})
    log("pass_checkout", order=order_id)
    return f"{link}{'&' if '?' in link else '?'}{query}"


def stripe_key():
    """YardViz's restricted Stripe key (Checkout Sessions: read), or None. Cached 15 minutes."""
    name = os.environ.get("STRIPE_KEY_PARAM")
    if not name:
        return None
    if time.time() - _stripe_key["loaded"] > 900:
        value = None
        try:
            value = client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"].strip()
        except ClientError as err:
            if err.response.get("Error", {}).get("Code") != "ParameterNotFound":
                log("stripe_key_error", code=err.response.get("Error", {}).get("Code", ""))
        if value and not KEY_RE.match(value):
            log("stripe_key_invalid")
            value = None
        _stripe_key.update(value=value, loaded=time.time())
    return _stripe_key["value"]


def fetch_session(session_id, key):
    """Ask Stripe for a Checkout Session. None if Stripe can't be reached or says no."""
    request = urllib.request.Request(STRIPE_API + session_id, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as err:
        log("stripe_session_error", status=err.code)
    except (urllib.error.URLError, TimeoutError, ValueError) as err:
        log("stripe_session_error", error=type(err).__name__)
    return None


def confirm(user, session_id):
    """Back from Stripe checkout: turn the pass on if Stripe confirms the payment.

    Returns "active" or "pending". Only Stripe's answer, fetched with our own key,
    can turn a pass on; the session id from the browser is just what to ask about.
    """
    if not SESSION_RE.match(session_id or ""):
        raise PassError("That isn't a Stripe checkout session.")
    if active_until(user):
        return "active"
    key = stripe_key()
    session = fetch_session(session_id, key) if key else None
    if session and session.get("status") == "complete" and session.get("payment_status") == "paid":
        order_id = session.get("client_reference_id") or ""
        order = table().get_item(Key={"pk": f"ORDER#{order_id}"}).get("Item") if ORDER_RE.match(order_id) else None
        if order and order.get("owner") == user["pk"]:
            ref = session.get("payment_intent")
            result = grant(order_id=order_id, payment_ref=ref if isinstance(ref, str) else session_id)
            if not result["already"]:
                send_active_email(result)
            return "active"
        log("pass_confirm_mismatch", id=user["pk"][:12])
    table().update_item(Key={"pk": user["pk"]}, UpdateExpression="SET pass_pending_at = :now",
                        ExpressionAttributeValues={":now": now()})
    log("pass_pending", id=user["pk"][:12], checked=bool(key))
    return "pending"


def grant(order_id=None, user_pk=None, pass_days=None, payment_ref=""):
    """Turn on a pass, or extend one that's still running.

    Give an order id (normal case) or a user key (a payment that arrived without
    one). Safe to repeat for the same order: a paid order is never applied twice.
    Returns {"email", "pass_until", "already"}.
    """
    if bool(order_id) == bool(user_pk):
        raise PassError("Give an order id or a user, not both.")
    pass_days = int(pass_days or days())
    order = None
    if order_id:
        if not ORDER_RE.match(order_id):
            raise PassError("That doesn't look like a YardViz order id (32 letters and digits).")
        order = table().get_item(Key={"pk": f"ORDER#{order_id}"}).get("Item")
        if not order:
            raise PassError("Order not found. Unpaid orders are deleted after 7 days; use --email instead.")
        user_pk = order["owner"]
    user = table().get_item(Key={"pk": user_pk}).get("Item")
    if not user:
        raise PassError("No YardViz account for that order or email.")
    if order and order.get("status") == "paid":
        return {"email": user["email"], "pass_until": int(order["pass_until"]), "already": True}

    t = now()
    running = int(user.get("pass_until", 0) or 0) > t
    until = max(t, int(user.get("pass_until", 0) or 0)) + pass_days * 86400
    # v24.3: a new Pass holds total_designs(); extending one with a total adds to it; a running Pass
    # bought before totals existed keeps no total, as sold.
    if not running:
        left = total_designs()
    elif user.get("pass_designs_left") is not None:
        left = int(user["pass_designs_left"]) + total_designs()
    else:
        left = None
    if order:
        try:
            table().update_item(
                Key={"pk": order["pk"]},
                UpdateExpression="SET #s = :paid, paid_at = :now, payment_ref = :ref, pass_until = :u "
                                 "REMOVE expires_at",
                ConditionExpression="#s = :open",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":paid": "paid", ":open": "open", ":now": t,
                                           ":ref": payment_ref or "", ":u": until},
            )
        except ClientError as err:
            if err.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                again = table().get_item(Key={"pk": order["pk"]})["Item"]
                return {"email": user["email"], "pass_until": int(again["pass_until"]), "already": True}
            raise
    update = "SET pass_until = :u"
    values = {":u": until}
    if left is not None:
        update += ", pass_designs_left = :left"
        values[":left"] = left
    if order:
        update += ", pass_orders = list_append(if_not_exists(pass_orders, :empty), :o)"
        values.update({":empty": [], ":o": [order_id]})
    table().update_item(Key={"pk": user_pk}, UpdateExpression=update + " REMOVE pass_pending_at",
                        ExpressionAttributeValues=values)
    log("pass_granted", id=user_pk[:12], order=order_id or "", days=pass_days)
    if order:  # paid through Stripe; manual grants from the admin portal aren't sales
        import funnel
        if not funnel.is_internal(user_pk):  # v24.3: a test purchase isn't a sale
            funnel.count("pass_paid")
    return {"email": user["email"], "pass_until": until, "already": False}


def send_active_email(result):
    """The "your pass is active" email. A failed send never undoes the pass."""
    try:
        emails.pass_active(result["email"], date_label(result["pass_until"]), designs_per_day(), total_designs())
        log("pass_email_sent")
    except Exception as err:  # noqa: BLE001 - SES sandbox or outage: the pass is already on
        log("pass_email_failed", error=type(err).__name__)


def revoke(user_pk):
    """End a pass now (after a refund). Returns the user's email."""
    user = table().get_item(Key={"pk": user_pk}).get("Item")
    if not user:
        raise PassError("No YardViz account for that email.")
    table().update_item(Key={"pk": user_pk}, UpdateExpression="SET pass_until = :now",
                        ExpressionAttributeValues={":now": now()})
    log("pass_revoked", id=user_pk[:12])
    return user["email"]
