#!/usr/bin/env python3
"""Run the design review on a finished design, to check the reviewer (ADR-0011).

Reads the design's before and after images from the media bucket and asks the
same question the worker asks. Read-only: nothing is saved.

Usage:
  python3 scripts/review_design.py DESIGN_ID
  python3 scripts/review_design.py DESIGN_ID --model us.anthropic.claude-sonnet-4-5-20250929-v1:0
"""
import argparse
import json
import os
import sys
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "app"))
os.environ.setdefault("AWS_REGION", "us-east-2")
os.environ.setdefault("TEXT_MODEL_REGION", "us-east-2")
os.environ.setdefault("TEXT_MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")


def stack_outputs():
    stack = boto3.client("cloudformation", region_name="us-east-2").describe_stacks(StackName="YardSiteStack")
    return {o["OutputKey"]: o["OutputValue"] for o in stack["Stacks"][0]["Outputs"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("design_id")
    parser.add_argument("--model", help="Bedrock model id for the review (default: the site's text model)")
    args = parser.parse_args()
    if args.model:
        os.environ["REVIEW_MODEL_ID"] = args.model
    outputs = stack_outputs()
    os.environ["TABLE_NAME"] = outputs["TableName"]
    import worker  # noqa: E402  (after the environment is set)

    design = boto3.resource("dynamodb", region_name="us-east-2").Table(outputs["TableName"]).get_item(
        Key={"pk": f"DESIGN#{args.design_id}"}).get("Item")
    if not design or design.get("status") != "done":
        raise SystemExit("No finished design with that id.")
    s3 = boto3.client("s3", region_name="us-east-2")
    bucket = outputs["MediaBucketName"]
    before = s3.get_object(Bucket=bucket, Key=design["before_key"])["Body"].read()
    after = s3.get_object(Bucket=bucket, Key=design["design_key"])["Body"].read()
    result = worker.review(before, after, design["prefs"], design.get("analysis") or {})
    print(json.dumps(result, indent=2, default=str))
    print("\nReviewer:", os.environ.get("REVIEW_MODEL_ID") or os.environ["TEXT_MODEL_ID"])
    print("Passes:", worker.passed(result), "| Note for the homeowner:", worker.friendly_note(result) or "(none)")


if __name__ == "__main__":
    main()
