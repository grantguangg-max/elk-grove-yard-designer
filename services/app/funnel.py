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
# Counts shown under the funnel, not steps of it (ADR-0019, ADR-0020).
EXTRAS = [
    ("next_area_shown", "Saw the next-area card"),        # browser
    ("next_area_clicked", "Started the next area"),       # browser
    ("match_used", "Matched a connected area"),
    ("plant_change", "Changed plants on a design"),
    ("photo_two_areas", "Photo showed two areas (corner lot)"),
    ("photo_not_home", "Photo wasn't a home yard, asked first"),
    ("not_home_design", "Continued with a photo that isn't a home yard"),
    ("photo_needs_area", "Photo with little ground, asked to highlight an area"),
    ("highlighted_design", "Highlighted an area in a photo with little ground"),
    ("view_added", "Added a second view of an area"),
    ("yard_measured", "Measured a front yard for the map"),
    ("rebate_pack_opened", "Opened their rebate pack"),     # browser
    ("guide_opened", "Opened the phone planting guide"),   # browser
    ("answer_yes", "Would use their plan: yes"),              # ADR-0077, first answer for a design
    ("answer_maybe", "Would use their plan: maybe"),
    ("answer_no", "Would use their plan: no"),
    ("home_plan", "Opened the whole-home plan"),
    ("home_quote", "Asked for whole-home quotes"),
    ("design_deleted", "Deleted a design"),
    ("rebate_offer_seen", "Saw the rebate offer"),          # browser
    ("rebate_offer_clicked", "Clicked the rebate offer"),   # browser
    ("more_choices_opened", "Opened More choices"),         # browser (v23)
    ("plants_step_opened", "Chose plants to replace"),      # browser (v23)
    ("mark_step_opened", "Marked the area themselves"),     # browser (v23)
    ("pro_choice_clicked", "Chose a landscaper (waitlist or quotes)"),  # browser (v24)
    ("home_cta_clicked", "Clicked a home page design button"),  # browser (v24.3)
    ("photo_checked", "Checked a photo of their own yard"),   # v24.3
    ("design_done", "Designs finished"),                      # v24.3, every design
    ("design_retried", "Designs that needed another render"),  # v24.3
    ("design_retry_fixed", "Extra renders that fixed the problem"),  # v25
    ("design_failed", "Designs that failed or were rejected"),  # v24.3
    ("quote_requested", "Asked for quotes"),                  # v24.3
    ("demo_started", "Opened the sample yard demo"),        # browser (v24.2)
    ("demo_result_viewed", "Saw the demo's design"),        # browser (v24.2)
    ("demo_to_design", "Went from the demo to their own design"),  # browser (v24.2)
]
BROWSER_EVENTS = {"result_viewed", "pass_offer_seen", "pass_offer_clicked", "plan_opened", "next_area_shown",
                  "next_area_clicked", "rebate_offer_seen", "rebate_offer_clicked",
                  "more_choices_opened", "plants_step_opened", "mark_step_opened", "pro_choice_clicked",
                  "demo_started", "demo_result_viewed", "demo_to_design", "home_cta_clicked", "rebate_pack_opened", "guide_opened"}
KEEP_DAYS = 400


# v24.3: the founder's own testing stays out of the counts. A device opts out with the
# yv_internal cookie (design.html?internal=on); the API sets `request_internal` from it for each
# request, and the worker from the design. A signed-in account seen with the cookie is listed in
# CONFIG#internal, so its counts stay out from any device.
INTERNAL_KEY = "CONFIG#internal"
request_internal = False
_internal = {"pks": set(), "at": 0.0}


def internal_pks():
    import time
    if time.time() - _internal["at"] > 300:
        try:
            item = table().get_item(Key={"pk": INTERNAL_KEY}).get("Item") or {}
            _internal["pks"] = set(item.get("pks") or [])
        except ClientError:
            pass
        _internal["at"] = time.time()
    return _internal["pks"]


def is_internal(who=None):
    return bool(request_internal) or (bool(who) and str(who) in internal_pks())


def mark_internal(pk):
    """List an account as the founder's own, so its counts stay out from any device."""
    try:
        table().update_item(Key={"pk": INTERNAL_KEY}, UpdateExpression="ADD pks :p",
                            ExpressionAttributeValues={":p": {str(pk)}})
        _internal["pks"].add(str(pk))
    except ClientError as err:
        log("funnel_error", step="mark_internal", code=err.response["Error"]["Code"])


def count(name, who=None):
    """Add one to today's count for this step (once per person per day if `who`)."""
    if is_internal(who):
        return False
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
    sums.update({name: 0 for name, _ in EXTRAS})
    for item in items:
        pk = item.get("pk", "")
        if not pk.startswith("EVENT#"):
            continue
        _, day, name = pk.split("#", 2)
        if day >= cutoff and name in sums:
            sums[name] += int(item.get("count", 0))
    return sums
