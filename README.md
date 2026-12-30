# YardViz — AI Yard Design for Greater Sacramento Homeowners

Upload a photo of your yard, pick a style and your must-haves (drought-tolerant, low maintenance, pet-friendly), and get an AI design concept plus a ballpark cost range. The optional $29 Project Pass turns it into a plan to plant: a shopping list, a planting map for front yards, a rebate pack and a phone guide. YardViz is a homeowner's planning tool first; finding a licensed (CSLB C-27) local landscaper is an optional last step.

> **Status:** 🚧 Early access — sign-in, photo upload, AI design, estimate and quote requests are built; Milestone A (public demo) January 2027.
> **Live site:** [yardviz.com](https://yardviz.com)

This is also a hands-on AWS architecture project. Every design choice is recorded in a decision log (see [`docs/adr/`](docs/adr/)), and the whole stack is defined as infrastructure-as-code with AWS CDK.

---

## What it does

1. **Upload:** the homeowner signs in with an emailed link; the browser resizes the photo, drops its metadata, and uploads it straight to S3.
2. **Check (seconds):** Rekognition screens the photo; Claude Haiku 4.5 on Amazon Bedrock confirms it's a yard, estimates its size, flags people, house numbers and plates, and pre-fills the homeowner's choices.
3. **Choose:** a style and a budget; everything else (size, lawn, what to keep, what changes, uses, features, sun, upkeep, colors, plants to avoid) is pre-filled from the photo under "More choices" ([ADR-0024](docs/adr/0024-quick-start.md)). Project Pass holders can pick their own plants from a checked list of about 270 (water use from WUCOLS, invasive ratings from Cal-IPC, pet safety from the ASPCA) or type any plant, and swap plants in a finished design ([ADR-0019](docs/adr/0019-choose-your-own-plants.md)). Each part of the home (front, back, side yards, parkway strip, or a named area) is an area of "My home"; a side yard can match a connected area's style, plants and materials ([ADR-0020](docs/adr/0020-my-home-areas.md)). A wide area can have up to four views (photos from different spots) designed as one garden; a photo fingerprint pre-selects the view a new photo was taken from, and Pass holders get a whole-home plan with one shopping list, the rebate cap counted once and one quote request ([ADR-0021](docs/adr/0021-views-and-whole-home-plan.md)). Homeowners can delete a design they don't want ([ADR-0022](docs/adr/0022-deleting-a-design.md)). The result page leads with the plan, the cost and the lawn rebate offer, then the Pass ([ADR-0023](docs/adr/0023-result-page-value-first.md)). Existing walks are kept pixel for pixel, designs add only landscaping, and matching applies only to the same style ([ADR-0025](docs/adr/0025-walks-landscaping-only-match-style.md)). The homepage leads with both ways in, the result page offers "I'll do it myself" or "I want professional help" right under the ballpark, and licensed landscapers have their own page ([ADR-0026](docs/adr/0026-first-screen-two-choices-trust.md)). "Try a sample yard" is a free interactive demo that makes no model calls ([ADR-0027](docs/adr/0027-free-interactive-demo.md)). Costs come only from the estimate, plants a design keeps aren't bought, the rebate line says whether a design meets the City's rules, a Pass includes 60 designs, and the funnel counts leave out the founder's own testing ([ADR-0028](docs/adr/0028-one-cost-honest-rebate-pass-total-clean-counts.md)). The image brief adds nothing to existing trees, adds lights only when asked, and protects the sidewalk's width and every walk to the door; the review and its one retry check all of it ([ADR-0029](docs/adr/0029-image-brief-no-stakes-lights-sidewalk-width.md)). The homeowner sees the picture as the model drew it; code measures the house, the paving and the kept plants against the photo, and one second drawing fixes what is wrong ([ADR-0032](docs/adr/0032-show-the-picture-as-drawn.md)).
4. **Plan:** Claude plans plants and materials for the Sacramento climate and the homeowner's budget.
5. **Redesign:** Claude writes a designer's brief (zones by landmark, plants, materials, what must stay); Google's Nano Banana 3 edits the photo to match it. Claude reviews the result and triggers one retry if the house changed or the style is off.
6. **Estimate:** deterministic code (not the LLM) turns the confirmed square footage, choices and a local rate table into a low–high range and compares it with the budget.
7. **Request quotes:** the homeowner picks up to 3 licensed landscapers and consents; each gets the lead by email.

## Architecture

_Architecture diagram coming in Week 5._
<!-- TODO: export the diagram to docs/architecture.png -->

| Layer | Services |
| --- | --- |
| Edge | Amazon CloudFront, Amazon S3 (static site, private via OAC), Route 53, ACM (WAF planned) |
| API | Amazon API Gateway (HTTP API), AWS Lambda (Python) |
| Async AI pipeline | Amazon SQS (+ DLQ), Lambda worker, Amazon Bedrock (Claude Haiku 4.5), Google Nano Banana 3 (gemini-nano-banana-3), Amazon Rekognition |
| Data | Amazon DynamoDB (on-demand, TTL), Amazon S3 (media bucket with lifecycle rules) |
| Email | Amazon SES |
| Guardrails | Daily quotas (DynamoDB), SQS concurrency cap, SSM kill switch, CloudWatch alarms + SNS, AWS Budgets |
| IaC | AWS CDK v2 (Python) |

Region: everything runs in the account's home region, **us-east-2 (Ohio)**, including Bedrock (us-west-2 is the fallback). Only the CloudFront certificate is in **us-east-1**.

## Cost and abuse controls

Image generation is the only meaningful per-request cost (~$0.08 per design), so it sits behind several layers:

- WAF rate limiting and CAPTCHA at the edge
- API Gateway route throttling
- A first "trial" design without an email: 1 per visitor a day, a shared pool of 10 a day for all trial designs, and per-network caps on a hashed IP ([ADR-0017](docs/adr/0017-guest-designs-sample-yard-and-design-emails.md))
- Per-account daily quota (verified email) and a global daily cap (DynamoDB conditional writes)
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
├── infra/            # AWS CDK app (Python): site_stack.py (S3 + CloudFront), backend.py (API, pipeline)
├── scripts/          # certificate request, Bedrock pre-flight check
├── tests/            # pytest + moto
├── services/app/     # Lambda code: api.py (HTTP API), worker.py (design pipeline)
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

3. In `infra/cdk.json`, set `domainName`, `appRegion` (the account's home region), `certificateArn`, and `senderEmail` (an address at your domain that sends the confirmation emails).
4. Store the Gemini API key (once) and check model access:

```bash
read -s -p "Gemini API key: " KEY && echo
aws ssm put-parameter --name /yardviz/gemini-api-key --type SecureString --value "$KEY" --region us-east-2
unset KEY
```

Then:

```bash
pip install -r requirements-dev.txt
python scripts/check_bedrock.py
```

5. Build the Pillow layer the design worker uses to line up before/after images (first time, and again only if `PILLOW_VERSION` in the script changes; [ADR-0010](docs/adr/0010-line-up-before-and-after-images.md)):

```bash
./scripts/build_layer.sh
```

6. Deploy:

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

7. Optional, to sell the Project Pass ([ADR-0012](docs/adr/0012-project-pass-with-stripe-payment-links.md)): in Stripe, create a Payment Link for a one-time product (price must match `passPriceLabel` in `infra/cdk.json`), set **After the payment** to redirect to `https://yardviz.com/pass.html?session_id={CHECKOUT_SESSION_ID}`, then store the link (test mode first). The Pass shows on the design page within 5 minutes:

```bash
aws ssm put-parameter --name /yardviz/pass-payment-link --type String --overwrite \
  --value "https://buy.stripe.com/test_your_link_id"
# stop selling:  --value off
```

   So passes turn on as soon as the buyer returns from checkout, add a Stripe **restricted key** with only **Checkout Sessions: Read** (Developers → API keys → Create restricted key; a sandbox key for a test link, a live key for a live link), and store it:

```bash
read -s -p "Restricted key (rk_...): " KEY && echo && aws ssm put-parameter --region us-east-2 --name /yardviz/stripe-secret-key --type SecureString --overwrite --value "$KEY"
```

   Without it, or when Stripe can't confirm a payment, the buyer sees "payment received" and you unlock by hand: copy the customer's email from the payment in Stripe (checkout locks it to their YardViz sign-in email) and run `python scripts/grant_pass.py --email <that email>`. The `aws` commands need `--region us-east-2` if your CLI defaults to another region.

8. Admin portal ([ADR-0014](docs/adr/0014-admin-portal-and-analytics.md)): after a deploy, create your admin account. Cognito emails a temporary password; sign in at `https://yardviz.com/admin.html` within 3 days, choose a new password and scan the QR code with an authenticator app.

```bash
./scripts/create_admin.sh grant@yardviz.com
```

   The help chat (Questions? button) answers from `services/app/chat_knowledge.md`; update that file when prices, terms or the rebate change ([ADR-0015](docs/adr/0015-help-chat-with-claude.md)). Read conversations in the admin portal's Chats tab.

   Homeowners can share designs as link-only pages at `/s/<id>` ([ADR-0013](docs/adr/0013-share-links-for-designs.md)).

9. Design emails ([ADR-0017](docs/adr/0017-guest-designs-sample-yard-and-design-emails.md)) are off until you turn them on. The "design ready" email goes only to people who left before their design finished, at most one a day ([ADR-0039](docs/adr/0039-fewer-ready-emails.md)). Once SES production access is approved:

   ```bash
   aws ssm put-parameter --name /yardviz/design-emails --value ready --overwrite   # "design ready" emails only
   aws ssm put-parameter --name /yardviz/mailing-address --value "PO Box 123, Elk Grove, CA 95759" --overwrite
   aws ssm put-parameter --name /yardviz/design-emails --value all --overwrite     # plus the day 2 / day 6 follow-ups
   ```

   The sample yard visitors can try lives in [`samples/`](samples/); replace it with `scripts/make_sample_yard.py`.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The Lambda tests run against mocked AWS (moto), so they need no AWS account.

## Decision log

See [`docs/adr/`](docs/adr/). New decisions start from [`0000-template.md`](docs/adr/0000-template.md).

## Disclaimer

YardViz is a referral service, not a contractor. Designs are AI-generated concepts and cost ranges are rough planning estimates, not bids. Homeowners contract with and pay licensed contractors directly.

## Author

Liqiang (Grant) Guan · [LinkedIn](https://linkedin.com/in/guangrant)
