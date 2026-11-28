# YardViz — AI Yard Design for Greater Sacramento Homeowners

Upload a photo of your yard, pick a style and your must-haves (drought-tolerant, low maintenance, pet-friendly), and get an AI design concept plus a ballpark cost range. If you like it, request quotes from licensed (CSLB C-27) local landscapers you choose.

> **Status:** 🚧 In development — Milestone A (public demo) targeted for January 2027.
> **Live site:** [yardviz.com](https://yardviz.com)

This is also a hands-on AWS architecture project. Every design choice is recorded in a decision log (see [`docs/adr/`](docs/adr/)), and the whole stack is defined as infrastructure-as-code with AWS CDK.

---

## What it does

1. **Upload:** the homeowner verifies their email and uploads one yard photo (JPEG/PNG, ≤ 10 MB) directly to S3.
2. **Analyze:** Claude Haiku 4.5 on Amazon Bedrock confirms it's a yard and lists what's in it.
3. **Redesign:** Stability AI *Control Structure* on Bedrock restyles the photo while keeping the yard's layout.
4. **Estimate:** deterministic code (not the LLM) turns the homeowner's square footage and a local rate table into a low–high cost range.
5. **Request quotes:** the homeowner picks up to 3 licensed landscapers and consents; each gets the lead by email.

## Architecture

_Architecture diagram coming in Week 5._
<!-- TODO: export the diagram to docs/architecture.png -->

| Layer | Services |
| --- | --- |
| Edge | Amazon CloudFront, AWS WAF, Amazon S3 (static site, private via OAC), Route 53, ACM |
| API | Amazon API Gateway (HTTP API), AWS Lambda (Python) |
| Async AI pipeline | Amazon SQS (+ DLQ), Lambda worker, Amazon Bedrock, Amazon Rekognition |
| Data | Amazon DynamoDB (on-demand, TTL), Amazon S3 (media bucket with lifecycle rules) |
| Email | Amazon SES |
| Guardrails | AWS Budgets (+ budget action), Cost Anomaly Detection, CloudWatch alarms, SSM Parameter Store |
| IaC | AWS CDK v2 (Python) |

Region: the account's home region for the app; Bedrock calls go to **us-west-2 (Oregon)**; the CloudFront certificate is in **us-east-1**.

## Cost and abuse controls

Image generation is the only meaningful per-request cost (~$0.08 per design), so it sits behind several layers:

- WAF rate limiting and CAPTCHA at the edge
- API Gateway route throttling
- Verified email required before upload
- Per-email daily quota and a global daily cap (DynamoDB conditional writes)
- SQS event-source maximum concurrency of 2 workers
- AWS Budgets alerts, plus a budget action that blocks Bedrock calls (kill switch)

Measured monthly cost: _TBD after the demo goes live._

## Privacy

- EXIF/GPS metadata is stripped from every upload.
- Original uploads are deleted after 30 days and generated designs after 90 days (S3 lifecycle rules).
- Leads are shared only with the landscapers the homeowner selects.
- Uploads are never used to train models.

## Repository layout

```
.
├── infra/            # AWS CDK app (Python) — stacks for site, API, pipeline, guardrails
├── services/         # Lambda function code (Python)
├── web/              # Static front end
├── docs/
│   ├── adr/          # Architecture decision records
│   └── architecture.png
└── README.md
```

## Getting started (developer)

Prerequisites: Python 3.12+, Node.js LTS, AWS CLI v2, AWS CDK v2, Docker, and AWS credentials for an account with Bedrock access.

This account's AWS-managed guardrails allow CloudFormation only in its home region, so everything deploys there, except the CloudFront certificate, which is created once in us-east-1 by a script ([ADR-0003](docs/adr/0003-home-region-and-us-east-1-certificate.md)).

1. Register the domain in Route 53 and wait for the status to show **Successful**.
2. Create the certificate (us-east-1) and note the ARN it prints:

```bash
./scripts/request-certificate.sh yourdomain.com
```

3. In `infra/cdk.json`, set `domainName`, `appRegion` (the account's home region) and `certificateArn`.
4. Deploy:

```bash
cd infra
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGION=$(python3 -c "import json; print(json.load(open('cdk.json'))['context']['appRegion'])")
cdk bootstrap aws://$ACCOUNT/$REGION   # first time only

cdk diff
cdk deploy
```

## Decision log

See [`docs/adr/`](docs/adr/). New decisions start from [`0000-template.md`](docs/adr/0000-template.md).

## Disclaimer

YardViz is a referral service, not a contractor. Designs are AI-generated concepts and cost ranges are rough planning estimates, not bids. Homeowners contract with and pay licensed contractors directly.

## Author

Liqiang (Grant) Guan · [LinkedIn](https://linkedin.com/in/guangrant)
