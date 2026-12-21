# ADR-0017: Designs before email, the sample yard, and design emails

Date: December 21, 2026
Status: Accepted

## Context

Every design used to start with an emailed sign-in link. That costs visitors a trip
to their inbox before they see anything, and while Amazon SES is still in its
sandbox, sign-in emails only reach verified addresses, so new visitors can't start
at all. Visitors also arrive on a laptop without a yard photo handy. And once
someone has a design, nothing reminds them about the plan, the rebate or the Pass.

## Decision

**Guests.** Choosing a photo, or the sample yard, starts a guest session when
there's none: a `GUEST#<id>` record and the same `yv_session` cookie (HttpOnly,
`Path=/api`, 7 days). The click-through line "By choosing a photo or the sample
yard, you agree to the Terms…" is recorded on the guest like the sign-up checkbox.

- Limits: 1 design a day per guest; guests share a daily pool of 10 (of the
  site's 20); at most 2 guest designs and 12 photo checks a day per network (a
  hashed IP, 2-day TTL), and 8 new guest sessions a day per network. All are
  `cdk.json` context or environment settings.
- The viewer's IP is read from the right-hand end of `X-Forwarded-For` (what
  CloudFront appended), not the client-supplied start (`common.viewer_ip`). The
  help chat's per-IP cap now uses the same function.
- Unsaved guest records, photos and designs expire after 7 days.
- Guests can see, vary (within their limit) and fit-to-budget their design. Sharing,
  quotes and the Project Pass need an account.

**Saving.** "Save this design" on the result sends the normal sign-in link, with
`claim_guest` stored on the account. When the link is opened (any browser), the
designs and photos move to the account and get the normal 90 / 30-day lifetimes,
today's guest design counts toward the 3 free designs ("2 more today"), the guest is
marked `claimed`, and the link lands on the saved design.

**Sample yard.** `samples/sample-yard.jpg` and its photo-check result
`samples/sample-yard.json` are deployed to the media bucket under `samples/`.
`POST /api/sample` copies the photo to `clean/` for the visitor and creates a
`PHOTO#` record from the saved check, so the rest of the flow is unchanged and no
photo check is spent. `scripts/make_sample_yard.py` makes both files from a new
photo. Until Grant's photos exist, it is the home page example.

**Design emails** (`followups.py`, `mailer.py`):

- Ready email (service): when a signed-in owner's design finishes, from the worker.
- Day 2 ("from yard design to a plan") and day 6 (rebate deadline, next steps):
  only to people who ticked "Send me occasional YardViz updates", as the privacy
  policy promises; one series per person, from their first finished design (or
  from saving a guest design). An hourly EventBridge rule runs the mailer, which
  scans `FOLLOWUP#` items that are due. The series ends when they buy the Pass,
  unsubscribe, or the design is gone.
- Every email has a per-person unsubscribe link (`GET /api/unsubscribe`, token on
  the user record). Marketing emails show the postal address CAN-SPAM requires.
- Off by default. `/yardviz/design-emails` = `off` | `ready` | `all` and
  `/yardviz/mailing-address` (SSM String parameters) turn them on without a
  deploy; follow-ups never send without an address.

## Alternatives considered

- *Anonymous designs with no record:* simpler, but nothing to attach the design
  to when they give an email, and no per-visitor limit.
- *CAPTCHA before a guest design:* stronger against bots, but another step and a
  third-party script. The pool and per-network caps bound the cost instead (at
  most 10 guest designs a day); a CAPTCHA can be added if the pool fills with junk.
- *Follow-ups to everyone with a design:* more reach, but the privacy policy says
  updates go only to people who opt in.
- *SES scheduled sends or Step Functions per person:* more moving parts than an
  hourly scan of a few items.

## Consequences

- Saving a design still needs an email to arrive: until SES production access is
  approved, only verified addresses can save. Guests can still design.
- A guest who clears cookies loses an unsaved design; the save card says so.
- The privacy policy and terms describe guests, the 7-day trial lifetime, hashed
  IP counters and the design emails (effective December 22, 2026).
