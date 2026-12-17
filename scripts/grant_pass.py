"""Turn on (or end) a homeowner's YardViz Project Pass after checking the payment in Stripe.

Stage A of ADR-0012: Stripe emails you about each payment. Open it in the Stripe
dashboard and copy the customer's email. Checkout locks it to the buyer's YardViz
sign-in email, so it always matches their account. Then run:

    python scripts/grant_pass.py --email owner@example.com

If you have the YardViz order id (Stripe's "Client reference ID", 32 letters and
digits; not the prod_ or test_ ids), this also records which order was paid:

    python scripts/grant_pass.py --order <client reference id> --payment <Stripe payment id>

After a refund in Stripe, end the pass:

    python scripts/grant_pass.py --email owner@example.com --revoke

The script finds the table from the YardSiteStack outputs, uses your normal AWS
credentials, and emails the homeowner when a pass is turned on (skip with --no-email).
Running it twice for the same order changes nothing.
"""
import argparse
import os
import sys
from pathlib import Path

import boto3

APP = Path(__file__).resolve().parents[1] / "services" / "app"


def stack_output(stack, key, region):
    outputs = boto3.client("cloudformation", region_name=region).describe_stacks(StackName=stack)["Stacks"][0]["Outputs"]
    for item in outputs:
        if item["OutputKey"] == key:
            return item["OutputValue"]
    raise SystemExit(f"Output {key} not found on stack {stack}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--order", help="the YardViz order id (Stripe's Client reference ID)")
    who.add_argument("--email", help="the buyer's YardViz email, when there's no order id")
    parser.add_argument("--payment", default="", help="Stripe payment id to record, e.g. pi_...")
    parser.add_argument("--days", type=int, default=30, help="pass length in days (default 30)")
    parser.add_argument("--revoke", action="store_true", help="end the pass now (after a refund)")
    parser.add_argument("--no-email", action="store_true", help="don't email the homeowner")
    parser.add_argument("--stack", default="YardSiteStack")
    parser.add_argument("--region", default="us-east-2")
    parser.add_argument("--sender", default="grant@yardviz.com")
    parser.add_argument("--designs-per-day", type=int, default=10, help="for the email; match the stack setting")
    args = parser.parse_args()

    os.environ.update({
        "AWS_REGION": args.region, "AWS_DEFAULT_REGION": args.region,
        "TABLE_NAME": stack_output(args.stack, "TableName", args.region),
        "SENDER_EMAIL": args.sender, "SITE_URL": "https://yardviz.com",
    })
    sys.path.insert(0, str(APP))
    import emails  # noqa: E402
    import passes  # noqa: E402
    from common import email_id, table  # noqa: E402

    try:
        if args.revoke:
            if args.order:
                order = table().get_item(Key={"pk": f"ORDER#{args.order}"}).get("Item")
                if not order:
                    raise passes.PassError("Order not found.")
                user_pk = order["owner"]
            else:
                user_pk = email_id(args.email)
            email = passes.revoke(user_pk)
            print(f"Pass ended for {email}. Refund the payment in Stripe if you haven't already.")
            return
        result = passes.grant(
            order_id=args.order, user_pk=email_id(args.email) if args.email else None,
            pass_days=args.days, payment_ref=args.payment,
        )
    except passes.PassError as err:
        raise SystemExit(f"Not done: {err}")

    until = passes.date_label(result["pass_until"])
    if result["already"]:
        print(f"Already done: this order's pass for {result['email']} runs until {until}. Nothing changed.")
        return
    print(f"Pass active for {result['email']} until {until}.")
    if args.no_email:
        return
    try:
        emails.pass_active(result["email"], until, args.designs_per_day)
        print("Emailed the homeowner.")
    except Exception as err:  # noqa: BLE001 - show any SES problem, the pass is already on
        print(f"The pass is on, but the email didn't send ({err}). While SES is in the sandbox it can only "
              "send to verified addresses; email the homeowner yourself.")


if __name__ == "__main__":
    main()
