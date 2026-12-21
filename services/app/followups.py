"""Design emails (ADR-0017): "your design is ready", then two follow-ups.

Who gets what
  * Ready email: a service email to signed-in owners when a design finishes.
  * Day 2 and day 6: only to people who ticked "Send me occasional YardViz updates"
    (that's what the privacy policy promises), one series per person, starting with
    their first finished design. It stops when they buy the Project Pass or unsubscribe.

Two settings in SSM Parameter Store turn this on without a deploy:
  /yardviz/design-emails    off | ready | all     (CDK creates it as "off")
  /yardviz/mailing-address  the postal address the law (CAN-SPAM) needs in every
                            marketing email; "none" until set. Follow-ups never go
                            out without it; the ready email doesn't need it.

Data: FOLLOWUP#<user pk> = {design, step (2 or 6), next_at, started_at}, kept up
to 10 days. The hourly mailer Lambda (mailer.py) sends what's due.
"""
import os
import secrets
import time

from botocore.exceptions import ClientError

import emails
import estimate
import passes
from common import client, log, now, table

DAY = 86400
STEPS = {2: 2 * DAY, 6: 6 * DAY}
REBATE_DEADLINE = "2027-02-28"
REBATE_DEADLINE_LABEL = "February 28, 2027"
MODES = ("off", "ready", "all")
_cache = {"at": 0, "mode": "off", "address": ""}


def settings():
    """(mode, postal address). Read from SSM at most once a minute."""
    if time.time() - _cache["at"] > 60:
        mode, address = "off", ""
        try:
            got = client("ssm").get_parameters(Names=[os.environ.get("EMAILS_MODE_PARAM", "/yardviz/design-emails"),
                                                      os.environ.get("MAILING_ADDRESS_PARAM", "/yardviz/mailing-address")])
            values = {p["Name"]: p["Value"] for p in got.get("Parameters", [])}
            mode = values.get(os.environ.get("EMAILS_MODE_PARAM", "/yardviz/design-emails"), "off").strip().lower()
            address = values.get(os.environ.get("MAILING_ADDRESS_PARAM", "/yardviz/mailing-address"), "").strip()
        except ClientError as err:
            log("email_settings_error", code=err.response.get("Error", {}).get("Code", ""))
        if mode not in MODES:
            mode = "off"
        if address.lower() in ("", "none", "-"):
            address = ""
        _cache.update(at=time.time(), mode=mode, address=address)
    return _cache["mode"], _cache["address"]


def reset_settings():
    _cache["at"] = 0


def unsubscribe_url(user):
    """A per-person unsubscribe link (the token is saved on the user the first time)."""
    token = user.get("unsub_token")
    if not token:
        token = secrets.token_urlsafe(18)
        table().update_item(Key={"pk": user["pk"]}, UpdateExpression="SET unsub_token = if_not_exists(unsub_token, :t)",
                            ExpressionAttributeValues={":t": token})
        user = table().get_item(Key={"pk": user["pk"]}).get("Item") or {**user, "unsub_token": token}
        token = user["unsub_token"]
    return f"{emails.site()}/api/unsubscribe?id={user['pk']}&t={token}"


def wants_series(user):
    return bool(user.get("updates_opt_in")) and not user.get("followups_off") and not passes.active_until(user)


def design_done(design):
    """Called by the worker when a design finishes. Never raises."""
    try:
        owner = design.get("owner", "")
        if not owner or owner.startswith("GUEST#"):
            return  # guests haven't given an email; saving the design starts the series
        mode, _ = settings()
        if mode == "off":
            return
        user = table().get_item(Key={"pk": owner}).get("Item")
        if not user or user.get("status") != "verified" or user.get("followups_off"):
            return
        emails.design_ready(user["email"], _design_facts(design), unsubscribe_url(user))
        log("design_ready_email", design=design["pk"][7:])
        if mode == "all":
            start(user, design["pk"][7:])
    except Exception as err:  # noqa: BLE001 - an email problem must never fail a design
        log("design_ready_email_error", error=type(err).__name__)


def start(user, design_id):
    """Start the day 2 / day 6 series for this person, once."""
    mode, address = settings()
    if mode != "all" or not address or not wants_series(user):
        return False
    t = now()
    try:
        table().put_item(Item={
            "pk": f"FOLLOWUP#{user['pk']}", "design": design_id, "step": 2, "next_at": t + STEPS[2],
            "started_at": t, "expires_at": t + 10 * DAY,
        }, ConditionExpression="attribute_not_exists(pk)")
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    if not user.get("series_started_at"):
        table().update_item(Key={"pk": user["pk"]}, UpdateExpression="SET series_started_at = :t",
                            ExpressionAttributeValues={":t": t})
    log("followups_started", id=user["pk"][:12])
    return True


def stop(user_pk):
    table().delete_item(Key={"pk": f"FOLLOWUP#{user_pk}"})


def send_due(items):
    """The mailer's work: send each due follow-up and move it on (or end it)."""
    mode, address = settings()
    sent = 0
    if mode != "all" or not address:
        return sent
    t = now()
    for item in items:
        if int(item.get("next_at", 0)) > t:
            continue
        user_pk = item["pk"][len("FOLLOWUP#"):]
        user = table().get_item(Key={"pk": user_pk}).get("Item")
        design = table().get_item(Key={"pk": f"DESIGN#{item.get('design', '')}"}).get("Item")
        if not user or not wants_series(user) or not design or design.get("status") != "done" \
                or design.get("owner") != user_pk:
            stop(user_pk)
            continue
        step = int(item.get("step", 2))
        try:
            if step == 2:
                emails.followup_plan(user["email"], _design_facts(design), unsubscribe_url(user), address)
            else:
                emails.followup_last(user["email"], _design_facts(design), unsubscribe_url(user), address,
                                     REBATE_DEADLINE_LABEL if time.strftime("%Y-%m-%d") <= REBATE_DEADLINE else None)
        except ClientError as err:
            log("followup_error", step=step, code=err.response.get("Error", {}).get("Code", ""))
            continue  # try again next hour; the item expires after 10 days anyway
        sent += 1
        log("followup_sent", step=step)
        if step == 2:
            table().update_item(Key={"pk": item["pk"]}, UpdateExpression="SET step = :s, next_at = :n",
                                ExpressionAttributeValues={":s": 6, ":n": int(item["started_at"]) + STEPS[6]})
        else:
            stop(user_pk)
    return sent


def unsubscribe(user_pk, token):
    """True if the link was valid. Stops the series and update emails."""
    user = table().get_item(Key={"pk": user_pk}).get("Item") if user_pk else None
    if not user or not token or not secrets.compare_digest(str(user.get("unsub_token", "")), str(token)):
        return False
    table().update_item(Key={"pk": user_pk},
                        UpdateExpression="SET followups_off = :t, updates_opt_in = :f, unsubscribed_at = :now",
                        ExpressionAttributeValues={":t": True, ":f": False, ":now": now()})
    stop(user_pk)
    log("unsubscribed", id=user_pk[:12])
    return True


def _design_facts(design):
    prefs = design.get("prefs") or {}
    labels = prefs.get("labels") or {}
    est = design.get("estimate") or {}
    try:
        grass = estimate.grass_sqft(prefs)
    except (KeyError, ValueError, TypeError):
        grass = 0
    return {
        "url": f"{emails.site()}/design.html#d={design['pk'][7:]}",
        "style": labels.get("style", "new"),
        "area": (labels.get("area") or "yard").lower(),
        "low": int(est.get("low", 0) or 0),
        "high": int(est.get("high", 0) or 0),
        "rebate": int(min(5000, grass * 2.5)) if grass else 0,
        "kept_until": time.strftime("%B %-d, %Y", time.gmtime(int(design.get("expires_at", now())) - 8 * 3600)),
    }
