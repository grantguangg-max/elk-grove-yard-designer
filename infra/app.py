#!/usr/bin/env python3
"""CDK entry point for the Elk Grove yard designer.

This AWS account is a "project" account in AWS's new sign-up experience.
AWS-managed service control policies allow CloudFormation (and so CDK) only
in the account's home region. Two consequences, recorded in ADR-0003:
  * Every stack deploys to the home region (context key "appRegion").
  * The CloudFront TLS certificate must live in us-east-1, where CloudFormation
    is blocked, so it is created once with scripts/request-certificate.sh and
    passed in by ARN (context key "certificateArn").
Bedrock calls go to us-west-2, which the policies allow from any region.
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
if ":us-east-1:" not in certificate_arn:
    raise SystemExit("certificateArn must be an ACM certificate in us-east-1 (CloudFront requirement).")

account = os.environ.get("CDK_DEFAULT_ACCOUNT")

# Tags on every resource, so costs can be filtered by project in Cost Explorer.
cdk.Tags.of(app).add("Project", "elk-grove-yard-designer")
cdk.Tags.of(app).add("ManagedBy", "cdk")

SiteStack(
    app,
    "YardSiteStack",
    domain_name=domain_name,
    certificate_arn=certificate_arn,
    env=cdk.Environment(account=account, region=app_region),
)

app.synth()
