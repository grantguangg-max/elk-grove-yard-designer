"""Project Pass: a one-time payment that raises a homeowner's daily design limit.

How a purchase works (ADR-0012):
  1. The signed-in homeowner clicks "Get the Project Pass". start_checkout() saves an
     ORDER item and returns the Stripe Payment Link with the order id attached as
     client_reference_id (and their email locked in, so the receipt goes there).
  2. They pay on Stripe's page; Stripe sends them back to /pass.html.
  3. Stage A: Grant checks the payment in the Stripe dashboard and runs
     scripts/grant_pass.py --order <client_reference_id>, which calls grant().
     Stage B: a Stripe webhook calls grant() instead. Nothing on the return page
     can turn a pass on: anyone can open that page.

Data (same table as everything else):
  ORDER#<id>   owner, status "open" (7-day TTL) or "paid" (kept: paid_at,
               payment_ref, pass_until)
  user item    pass_until (epoch seconds), pass_orders (order ids)

The Stripe Payment Link lives in the SSM parameter named by PASS_LINK_PARAM, so it
can move from test mode to live mode (or be switched off) without a deploy. While
the parameter is missing, empty or "off", the Pass isn't offered.
"""
import os
import re
import time
import urllib.parse
import uuid

from botocore.exceptions import ClientError

from common import client, log, now, table

ORDER_RE = re.compile(r"^[0-9a-f]{32}$")
OPEN_ORDER_TTL = 7 * 24 * 3600
LINK_PREFIX = "https://buy.stripe.com/"
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

_link = {"value": None, "checked": 0}


class PassError(Exception):
    pass


def days():
    return int(os.environ.get("PASS_DAYS", "30"))


def designs_per_day():
    return int(os.environ.get("PASS_DESIGNS_PER_DAY", "10"))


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
            except ClientError:
                value = None
        if not value or not value.startswith(LINK_PREFIX):
            value = None
        _link.update(value=value, checked=time.time())
    return _link["value"]


def offer(user):
    """What the design page needs to show the Pass."""
    until = active_until(user)
    return {
        "available": payment_link() is not None,
        "active_until": until or None,
        "active_until_label": date_label(until) if until else None,
        "price": price_label(),
        "days": days(),
        "designs_per_day": designs_per_day(),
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
    until = max(t, int(user.get("pass_until", 0) or 0)) + pass_days * 86400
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
    if order:
        update += ", pass_orders = list_append(if_not_exists(pass_orders, :empty), :o)"
        values.update({":empty": [], ":o": [order_id]})
    table().update_item(Key={"pk": user_pk}, UpdateExpression=update, ExpressionAttributeValues=values)
    log("pass_granted", id=user_pk[:12], order=order_id or "", days=pass_days)
    return {"email": user["email"], "pass_until": until, "already": False}


def revoke(user_pk):
    """End a pass now (after a refund). Returns the user's email."""
    user = table().get_item(Key={"pk": user_pk}).get("Item")
    if not user:
        raise PassError("No YardViz account for that email.")
    table().update_item(Key={"pk": user_pk}, UpdateExpression="SET pass_until = :now",
                        ExpressionAttributeValues={":now": now()})
    log("pass_revoked", id=user_pk[:12])
    return user["email"]
