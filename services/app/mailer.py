"""Hourly mailer (ADR-0017): sends the day 2 and day 6 follow-ups that are due."""
from boto3.dynamodb.conditions import Attr

import followups
from common import log, now, table


def handler(event, context):
    mode, address = followups.settings()
    if mode != "all" or not address:
        return {"sent": 0, "skipped": "off" if mode != "all" else "no mailing address"}
    items, start = [], None
    while True:
        kwargs = {"FilterExpression": Attr("pk").begins_with("FOLLOWUP#") & Attr("next_at").lte(now())}
        if start:
            kwargs["ExclusiveStartKey"] = start
        page = table().scan(**kwargs)
        items += page.get("Items", [])
        start = page.get("LastEvaluatedKey")
        if not start:
            break
    sent = followups.send_due(items)
    log("mailer_run", due=len(items), sent=sent)
    return {"sent": sent}
