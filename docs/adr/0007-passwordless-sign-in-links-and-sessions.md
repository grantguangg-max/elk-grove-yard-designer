# ADR-0007: Passwordless sign-in links with server-side sessions instead of Cognito

- **Status:** Accepted
- **Date:** 2026-12-14
- **Decider:** Grant Guan

## Context

- Homeowners must prove they own an email address before using paid AI calls (abuse control) and so quote requests can reach them.
- Users visit a few times at most; a password would be friction and something to secure.
- The waitlist (ADR-0005) already sends one-time links through SES and stores users in DynamoDB.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. One-time sign-in link by email; random session id in an HttpOnly cookie; session stored hashed in DynamoDB with a 7-day TTL | No passwords; reuses ADR-0005 code; sessions revocable by deleting an item; no new service | I own the security details (token hashing, cookie flags, expiry) |
| B. Amazon Cognito user pool (email OTP / passwordless) | Managed, standard tokens, MFA available | More setup (hosted UI or custom flows, JWT validation); harder to explain line by line; extra cost tier for some features |
| C. No sign-in; captcha only | Least friction | No verified contact for quotes; weak abuse control for paid calls |

## Decision

We chose **A** because it's the smallest secure design that reuses the code already deployed and stays fully explainable.

Security details:
- Link tokens: 32 random bytes; only a SHA-256 hash is stored; valid 48 hours; single use (conditional delete on verify); at most one email per address per minute.
- Sessions: 32 random bytes in a cookie with `HttpOnly; Secure; SameSite=Lax; Path=/api`; stored as a hash with a 7-day TTL; logout deletes the item.
- The user key is a hash of the email, so emails never appear in URLs or logs. Responses don't reveal whether an address already has an account.

## Consequences

- **Good:** no passwords to leak; one table; 7-day sessions survive a browser restart.
- **Bad / trade-offs:** sign-in depends on email delivery (SES production access and the domain's reputation); no MFA.
- **Follow-ups:** move to Cognito if YardViz ever adds landscaper accounts with dashboards.

## Well-Architected pillars touched

- [ ] Operational excellence
- [x] Security
- [x] Reliability
- [ ] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

Landscaper accounts, roles, or social sign-in are needed.

## Interview summary (30 seconds)

> Homeowners sign in with a one-time link, no password. The link carries a random token whose hash is stored with a 48-hour expiry and is consumed on first use. Clicking it creates a random session id, stored hashed in DynamoDB with a TTL, sent back as an HttpOnly, Secure, SameSite cookie scoped to /api. I considered Cognito, but for occasional consumer visits this was simpler, cheaper, and every line is something I can explain.
