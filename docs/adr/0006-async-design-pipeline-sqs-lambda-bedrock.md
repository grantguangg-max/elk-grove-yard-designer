# ADR-0006: Run the AI design pipeline asynchronously (SQS + worker Lambda) with layered cost controls

- **Status:** Accepted
- **Date:** 2026-12-14
- **Decider:** Grant Guan

## Context

- A design needs a photo check, a vision call (Claude Haiku 4.5), an image generation (Stability AI Control Structure, ~$0.08) and an estimate. Image generation takes 20-60 seconds.
- API Gateway HTTP APIs time out at 30 seconds, so the work can't run inside the request.
- Budget is $100-200 in credits; image generation is the only real per-request cost, and Marketplace model charges may not be covered by credits.
- Photos are personal data: they must not carry GPS data, and must be deleted on a schedule.
- CloudFormation is allowed only in us-east-2 (ADR-0003), so AWS WAF for CloudFront isn't available through CDK yet.

## Options considered

| Option | Pros | Cons | Est. monthly cost at 20 designs/day |
| --- | --- | --- | --- |
| A. API puts a job on SQS; a worker Lambda (max 2 concurrent) does the work; the page polls for status | Fits the 30 s API limit; built-in retries and a dead-letter queue; concurrency cap bounds spend; simple to explain | Polling instead of push; two Lambdas | ~$50 (almost all image generation) |
| B. Step Functions workflow | Visual workflow, per-step retries | More pieces and cost for a 4-step linear job | ~$50 + state transitions |
| C. Synchronous call in the API Lambda | Simplest | Breaks on the 30 s API timeout; no retry or concurrency control | n/a |

## Decision

We chose **A** because it fits the API timeout, gives retries and a dead-letter queue for free, and lets one setting (`max_concurrency = 2`) cap how fast money can be spent.

Cost and abuse controls, in layers:
1. Verified email required (ADR-0007).
2. API stage throttle: 10 requests/second, burst 20.
3. Per-user daily quota (3) and site-wide daily cap (20), enforced with DynamoDB conditional writes.
4. SQS event source maximum concurrency of 2.
5. Kill switch: SSM parameter `/yardviz/designs-enabled`; set it to `false` to pause new designs without a deploy.
6. CloudWatch alarms (dead-letter queue, worker errors, API errors) emailed through SNS.

Privacy: the browser resizes and re-encodes the photo (dropping EXIF), then uploads straight to a private S3 bucket with a presigned POST that limits size and type. The worker strips any remaining metadata with a small pure-Python JPEG parser (no Pillow layer to build), checks the photo with Rekognition moderation, and deletes the original upload. S3 lifecycle rules delete cleaned photos after 30 days and designs after 90.

The cost estimate is deterministic code with a rate table (`services/app/estimate.py`), not model output, so it is explainable and testable. The rates are placeholders until validated with landscapers.

## Consequences

- **Good:** worst-case spend is bounded (about 20 designs/day, roughly $1.60/day); every step has a clear failure message for the homeowner; 39 unit tests run against mocked AWS.
- **Bad / trade-offs:** polling every 3 seconds; worst case one design waits for the 2 workers; HEIC photos only work where the browser can decode them.
- **Follow-ups:** AWS Budgets action that flips the kill switch automatically; WAF once a us-east-1 path is decided; validate the estimate rates; a landscaper partner list (`services/app/partners.json`).

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [x] Reliability
- [x] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

More than ~50 designs/day, image generation cost changes, or a step needs human review (then Step Functions).

## Interview summary (30 seconds)

> Image generation takes up to a minute and HTTP APIs time out at 30 seconds, so the API only validates the request, checks quotas and drops a message on SQS. A worker Lambda capped at two concurrent runs does the work: strip metadata, moderate with Rekognition, have Claude Haiku look at the yard and plan plants, then have Stability's Control Structure model redesign the photo while keeping the house and layout. The page polls for status. Spend is bounded in layers: verified email, per-user and global daily quotas with DynamoDB conditional writes, the concurrency cap, and an SSM kill switch.
