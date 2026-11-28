# ADR-0004: Host the site on private S3 + CloudFront (OAC) instead of Amplify Hosting

- **Status:** Proposed
- **Date:** 2026-11-25
- **Decider:** Grant Guan

## Context

- The front end is static HTML, CSS and JavaScript.
- The bucket must not be public; uploads and API calls will later share the same CloudFront distribution and WAF.
- I need to explain the hosting layer in interviews, not just use it.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Private S3 + CloudFront with Origin Access Control, in CDK | Bucket fully private; one distribution can later front `/api/*` and carry WAF; every piece visible in code | More pieces to wire (certificate, DNS, cache invalidation) |
| B. Amplify Hosting | Deploy on git push, preview branches, managed TLS | Hides the CloudFront and S3 setup; harder to put the API and WAF behind the same distribution on my terms |
| C. S3 static website hosting (public bucket) | Simplest | Public bucket; no HTTPS on the custom domain without CloudFront anyway |

## Decision

We chose **A** because it keeps the bucket private (only this CloudFront distribution can read it, via OAC), gives one edge layer for the site, API and WAF, and is fully defined in CDK.

## Consequences

- **Good:** no public bucket; HTTPS with TLS 1.2+; security headers on every response; cheapest price class; cache cleared automatically on each deploy.
- **Bad / trade-offs:** no automatic preview deploys; I run `cdk deploy` myself (GitHub Actions comes in Week 6).
- **Follow-ups:** move to the CloudFront flat-rate Free plan with WAF once the account is on the Paid plan (ADR-0013).

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [ ] Reliability
- [x] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

The front end needs server-side rendering, or preview environments per branch become important.

## Interview summary (30 seconds)

> The bucket is completely private. CloudFront reads it through Origin Access Control, and the bucket policy allows only that one distribution. I chose this over Amplify because I wanted one edge layer that will also front my API and carry WAF rules, and because I wanted every piece of it visible in my CDK code.
