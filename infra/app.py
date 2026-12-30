#!/usr/bin/env python3
"""CDK entry point for the Elk Grove yard designer.

This AWS account is a "project" account in AWS's new sign-up experience.
AWS-managed service control policies allow CloudFormation (and so CDK) only
in the account's home region. Two consequences, recorded in ADR-0003:
  * Every stack deploys to the home region (context key "appRegion").
  * The CloudFront TLS certificate must live in us-east-1, where CloudFormation
    is blocked, so it is created once with scripts/request-certificate.sh and
    passed in by ARN (context key "certificateArn").
Bedrock runs in the home region (us-east-2), with us-west-2 as a fallback.
"""
import os

import aws_cdk as cdk

from stacks.site_stack import SiteStack

app = cdk.App()


def required_context(key: str, example: str) -> str:
    value = app.node.try_get_context(key)
    if not value or str(value).startswith("CHANGE-ME"):
        raise SystemExit(f'Set "{key}" in infra/cdk.json, e.g. "{key}": "{example}"')
    return value


domain_name = required_context("domainName", "elkgroveyards.com")
app_region = required_context("appRegion", "us-west-1")
certificate_arn = required_context(
    "certificateArn", "arn:aws:acm:us-east-1:123456789012:certificate/abcd-..."
)
sender_email = required_context("senderEmail", "grant@yardviz.com")
if not sender_email.endswith("@" + domain_name):
    raise SystemExit(f"senderEmail must be an address at {domain_name} (the SES identity).")

# Settings for the API and design pipeline (see infra/cdk.json).
config = {
    "senderEmail": sender_email,
    "notifyEmail": required_context("notifyEmail", "grant@yardviz.com"),
    "textModelId": required_context("textModelId", "us.anthropic.claude-haiku-4-5-20251001-v1:0"),
    "textModelRegion": required_context("textModelRegion", "us-east-2"),
    # Google's Nano Banana 3 edits the photo, following Claude's brief (ADR-0009, ADR-0032).
    "geminiModel": required_context("geminiModel", "gemini-nano-banana-3"),
    "geminiKeyParameter": required_context("geminiKeyParameter", "/yardviz/gemini-api-key"),
    "dailyDesignsPerUser": int(app.node.try_get_context("dailyDesignsPerUser") or 3),
    "dailyDesignsTotal": int(app.node.try_get_context("dailyDesignsTotal") or 20),
    "dailyDesignsKeptForPass": int(app.node.try_get_context("dailyDesignsKeptForPass") or 0),
    "dailyDesignsPerGuest": int(app.node.try_get_context("dailyDesignsPerGuest") or 1),
    "dailyGuestDesignsTotal": int(app.node.try_get_context("dailyGuestDesignsTotal") or 10),
    "segmentModel": app.node.try_get_context("segmentModel") or "gemini-3.8-flash",
    "dailyPhotoChecksPerUser": int(app.node.try_get_context("dailyPhotoChecksPerUser") or 15),
    "dailyPhotoChecksTotal": int(app.node.try_get_context("dailyPhotoChecksTotal") or 300),
    # Project Pass (ADR-0012). The price label must match the Stripe Payment Link.
    "passDays": int(app.node.try_get_context("passDays") or 30),
    # Help chat (ADR-0015): site-wide questions a day, and per network address.
    "chatDailyTotal": int(app.node.try_get_context("chatDailyTotal") or 400),
    "chatPerIp": int(app.node.try_get_context("chatPerIp") or 60),
    "passDesignsPerDay": int(app.node.try_get_context("passDesignsPerDay") or 10),
    "passPriceLabel": app.node.try_get_context("passPriceLabel") or "$29",
}

if ":us-east-1:" not in certificate_arn:
    raise SystemExit("certificateArn must be an ACM certificate in us-east-1 (CloudFront requirement).")

account = os.environ.get("CDK_DEFAULT_ACCOUNT")

# Tags on every resource, so costs can be filtered by project in Cost Explorer.
cdk.Tags.of(app).add("Project", "elk-grove-yard-designer")
cdk.Tags.of(app).add("ManagedBy", "cdk")

if app.node.try_get_context("testSite") == "true":
    # Only the test copy, with its own data and address (ADR-0075). A normal deploy never sees it, and this one never touches the live stack.
    from stacks.preview_stack import PreviewStack
    PreviewStack(app, "YardTestStack", config=config, env=cdk.Environment(account=account, region=app_region))
else:
    SiteStack(
        app,
        "YardSiteStack",
        domain_name=domain_name,
        certificate_arn=certificate_arn,
        config=config,
        env=cdk.Environment(account=account, region=app_region),
    )

app.synth()
