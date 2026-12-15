# ADR-0005: Collect waitlist sign-ups with double opt-in on HTTP API + Lambda + DynamoDB + SES, behind the site's CloudFront

- **Status:** Accepted; the waitlist form was replaced by sign-in links in [ADR-0007](0007-passwordless-sign-in-links-and-sessions.md) (same API, table and SES setup)
- **Date:** 2026-12-14
- **Decider:** Grant Guan

## Context

- Before the AI design feature is ready, the site needs a way to collect interest from homeowners (and landscapers) so January outreach can point to a live page that does something.
- Sign-ups must be real people who agreed to hear from us: fake or mistyped addresses would hurt the new domain's email reputation, and CAN-SPAM and the privacy policy promise consent.
- The same pieces (API Gateway, Lambda, DynamoDB, SES, email verification) are needed later for "verify your email before uploading a photo", so building them now is not throwaway work.
- Budget: effectively $0/month at waitlist volume. Abuse must not be able to run up Lambda or SES costs.
- The account's guardrails allow CloudFormation only in us-east-2 (ADR-0003), so AWS WAF for CloudFront (which must be created in us-east-1) is not available through CDK yet.

## Options considered

| Option | Pros | Cons | Est. monthly cost |
| --- | --- | --- | --- |
| A. API Gateway HTTP API + Lambda + DynamoDB, confirmation email via SES, reached at `/api/*` through the existing CloudFront distribution | One domain, no CORS; stage throttling; reusable for the photo-upload flow; every piece in CDK | Most code to write and test; SES starts in sandbox and needs a production-access request | ~$0 (free tier; SES $0.10 per 1,000 emails) |
| B. Third-party form (Google Forms, Mailchimp, Tally) | Fastest; no code | Lead data lives outside AWS; no reuse for the product; teaches nothing for the portfolio | $0 to ~$15 |
| C. Lambda function URL instead of API Gateway | Simplest API; no API Gateway resource | No built-in throttling or routing; only Lambda concurrency limits to cap abuse, and new accounts have very little concurrency to reserve | ~$0 |
| D. REST API (v1) instead of HTTP API | Usage plans, API keys, request validation, direct WAF support | About 3.5x the price per request; more configuration for features a public form can't use (API keys would sit in the browser) | ~$0 |

## Decision

We chose **A** because it gives one domain for the site and API (no CORS, and later one WAF), real throttling at the API stage, and it builds exactly the pieces the photo-upload flow needs next.

Details that matter:
- **Double opt-in.** The sign-up is saved as `pending` and SES emails a one-time link. Only a click on that link marks it `verified`. Unconfirmed sign-ups are deleted by DynamoDB TTL after 7 days.
- **Privacy by design.** The table key is a SHA-256 hash of the email, so the email never appears in a URL or a log line; only a hash of the one-time token is stored; logs carry no personal data.
- **Abuse controls without WAF:** stage throttle of 2 requests/second (burst 5), a hidden honeypot field, at most one email per address per minute (DynamoDB conditional write), the same answer for new and existing addresses (no list probing), and a 4 KB body limit.
- **Email setup:** SES domain identity with Easy DKIM (signs as yardviz.com, so DMARC passes) and a custom MAIL FROM domain, `mail.yardviz.com`. CDK writes all of these DNS records; none touch the Zoho records at the apex.
- **Least privilege:** the function can only Get/Put/Update items in its one table, and can only send email from `grant@yardviz.com`.

## Consequences

- **Good:** working sign-up flow for January outreach; verified email list in DynamoDB; reusable verify-email pattern for uploads; 14 unit tests against mocked AWS (moto).
- **Bad / trade-offs:** SES sandbox until AWS approves production access (until then, only verified addresses receive mail); the execute-api URL is still reachable directly (throttle applies there too); CloudFront's distribution-wide 403/404 error pages also apply to `/api/*`.
- **Follow-ups:**
  - Request SES production access (console, us-east-2).
  - Add WAF rate limiting once a us-east-1 path is decided (ADR-0013).
  - Add an unsubscribe link before sending any launch email.
  - CloudWatch alarm on Lambda errors and SES bounce/complaint rate (Week 6 guardrails).
  - Optional: CloudFront custom origin header checked by the function, to block direct calls to execute-api.

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [x] Reliability
- [ ] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

Sign-ups exceed ~100/day or show bot patterns (add WAF and CAPTCHA), SES bounce rate passes 2%, or a mailing-list tool becomes necessary for launch emails.

## Interview summary (30 seconds)

> I needed a waitlist that only collects real, consenting emails, at near-zero cost and without exposing new infrastructure to abuse. I put an HTTP API behind the site's existing CloudFront distribution at /api/*, so the browser talks to one domain with no CORS. A Python Lambda validates the form, writes a pending item to DynamoDB keyed by a hash of the email, and sends a one-time confirmation link through SES; clicking it marks the lead verified, and TTL deletes anything unconfirmed after seven days. I chose HTTP API over a function URL for stage throttling and over REST API for cost, and I kept personal data out of URLs and logs.
