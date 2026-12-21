# ADR-0014: Admin portal with Cognito MFA, and cookieless analytics

Date: 2026-12-21
Status: Accepted

## Context

Supporting homeowners meant running scripts from a laptop: no view of a
homeowner's designs, Pass or quote requests, and no picture of how the site is
doing. Separately, there was no visitor analytics at all. The privacy policy
promises no advertising or tracking cookies, which rules out Google Analytics
without a policy rewrite and an opt-out for California visitors.

## Decision

### Analytics
Cloudflare Web Analytics, added as a script tag on public pages and share pages
(not the admin page). Free, cookieless, no DNS change or proxy needed, so the
AWS setup is unchanged. It answers "how many visitors, which pages, from where";
the admin dashboard answers "what did they do" from YardViz's own data.

### Admin portal (`/admin.html`)
- **Identity: a separate Cognito user pool for admins only.** Self sign-up off,
  authenticator-app MFA required, 14-character passwords, Essentials plan for
  managed login (free under 10,000 monthly users). Admins are created with
  `scripts/create_admin.sh`. Homeowner sign-in (ADR-0007) is unchanged; an
  inbox compromise can't reach admin.
- **Sign-in: Cognito managed login, authorization code + PKCE.** Cognito's pages
  handle the password, the QR-code MFA setup and every sign-in; YardViz code
  never sees an admin password. Tokens live in `sessionStorage` (gone when the
  tab closes); access tokens last 1 hour, refresh tokens 8 hours. The page
  loads its public settings from `/admin-config.json`, written at deploy.
- **Authorization at the edge of the API.** `/api/admin/*` routes use an API
  Gateway JWT authorizer (issuer = the admin pool, audience = the portal's app
  client), so an invalid or expired token never invokes a Lambda. The Lambda
  also requires the `admins` group.
- **Least privilege: its own Lambda and role.** Only the admin function may
  Scan the table; the public API function still can't. Admin actions are
  logged with the admin's id (CloudWatch, kept one year), never the
  homeowner's email.
- **Scope:** dashboard (today / 7 / 30 days, 14-day charts, latest designs),
  homeowner lookup by email (account, Pass, orders, designs with images,
  quote requests, share links), grant/extend/end a Pass, turn off a share
  link. Payments and refunds stay in Stripe.

## Alternatives considered

- *Google Analytics 4:* richest reports, but cookies and third-party tracking
  contradict the privacy policy and need CCPA opt-out handling. Rejected for now.
- *Admin flag on the homeowner email sign-in:* quickest, but makes the inbox a
  single factor for every customer's data. Rejected.
- *CLI scripts only:* smallest attack surface, but no dashboard and no phone
  access. Kept (`scripts/grant_pass.py`) as the fallback.
- *QuickSight or Athena for the dashboard:* overkill and not free at this size.

## Consequences

- The summary and order lookup **scan** the table. Fine for a few thousand items
  (well under a second, cents a month). Before tens of thousands, add daily
  counter items and an index on `owner`.
- The JWT authorizer caches validation; a deleted admin's existing access token
  works until it expires (at most 1 hour). Disable the user and wait, or rotate
  the app client, for an immediate cut-off.
- Cognito's built-in email can send about 50 messages a day: plenty for invites.
