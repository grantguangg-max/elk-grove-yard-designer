"""First-party funnel counts for the admin dashboard (ADR-0016).

Counts, never content: EVENT#<day>#<name> holds a number. An optional `who`
(a user key or a hashed network address) counts each person once a day per step,
using a short-lived SEEN#<day>#<name>#<who> marker. Nothing here is personal data
beyond that hash, and markers expire after 2 days.
"""
from botocore.exceptions import ClientError

from common import log, now, sha256, table, today

# Steps, in funnel order. Browser-reported steps are marked.
STEPS = [
    ("guest_started", "Tried it without an email"),
    ("guest_design", "Made a trial design"),
    ("signin_requested", "Asked for a sign-in link"),
    ("signed_in", "Signed in"),
    ("guest_saved", "Saved a trial design"),
    ("first_design", "Made a first design (signed in)"),
    ("result_viewed", "Viewed a result"),            # browser
    ("pass_offer_seen", "Saw the Pass offer"),        # browser
    ("pass_offer_clicked", "Clicked the Pass offer"),  # browser
    ("checkout_started", "Started checkout"),
    ("pass_paid", "Bought the Pass"),
]
BROWSER_EVENTS = {"result_viewed", "pass_offer_seen", "pass_offer_clicked", "plan_opened"}
KEEP_DAYS = 400


def count(name, who=None):
    """Add one to today's count for this step (once per person per day if `who`)."""
    day = today()
    try:
        if who:
            try:
                table().put_item(Item={"pk": f"SEEN#{day}#{name}#{sha256(str(who))[:20]}", "expires_at": now() + 2 * 86400},
                                 ConditionExpression="attribute_not_exists(pk)")
            except ClientError as err:
                if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    return False
                raise
        table().update_item(Key={"pk": f"EVENT#{day}#{name}"}, UpdateExpression="ADD #c :one SET expires_at = :ttl",
                            ExpressionAttributeNames={"#c": "count"},
                            ExpressionAttributeValues={":one": 1, ":ttl": now() + KEEP_DAYS * 86400})
        return True
    except ClientError as err:  # a counter must never break the real request
        log("funnel_error", step=name, code=err.response["Error"]["Code"])
        return False


def totals(items, days_back):
    """Sum EVENT items (from a table scan) over the last `days_back` days, by step."""
    import time
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(now() - 8 * 3600 - (days_back - 1) * 86400))
    sums = {name: 0 for name, _ in STEPS}
    sums["plan_opened"] = 0
    sums["sample_started"] = 0
    for item in items:
        pk = item.get("pk", "")
        if not pk.startswith("EVENT#"):
            continue
        _, day, name = pk.split("#", 2)
        if day >= cutoff and name in sums:
            sums[name] += int(item.get("count", 0))
    return sums
