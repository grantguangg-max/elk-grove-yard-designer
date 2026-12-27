# ADR-0012: Sell a one-time Project Pass through a Stripe Payment Link, switched on by hand first

- **Status:** Accepted
- **Date:** 2026-12-16
- **Decider:** Grant Guan

## Context

The business strategy (December 2026) tests whether homeowners will pay before building anything heavier: a one-time $29 Project Pass that raises the daily design limit for 30 days. The test runs January to March 2027, at an expected 5 to 20 sales a month. Requirements:

- A good checkout on phones (Apple Pay, Google Pay, cards) without handling card data.
- Little code and no new always-on services; the founder works 3 to 5 hours a week.
- A pass must only turn on for a real payment, and never twice for one payment.
- The same design should grow into automatic fulfilment without a rewrite.

Options considered: Stripe Payment Links (2.9% + 30¢), Square Payment Links (3.3% + 30¢ on the free plan), PayPal Checkout with a Venmo button (3.49% + 49¢, needs a JavaScript SDK and two server routes), a merchant of record such as Paddle or Lemon Squeezy (5% + 50¢), and a Venmo business QR code (1.9% + 10¢, but no way for the site to know a payment arrived).

## Decision

- **Stripe Payment Link** for one product, "YardViz Project Pass", $29 one-time. After payment Stripe redirects to `/pass.html?session_id={CHECKOUT_SESSION_ID}`.
- **The link lives in SSM** (`/yardviz/pass-payment-link`), set by hand, not by CDK. Switching from test mode to live mode, or turning sales off (`off`), needs no deploy. Only `https://buy.stripe.com/` links are accepted.
- **Orders tie payments to accounts.** `POST /api/pass/checkout` saves `ORDER#<id>` (open orders expire after 7 days) and returns the link with `client_reference_id=<order id>` and `locked_prefilled_email=<account email>`. The order id is random, so the URL carries nothing secret.
- **Stage A, by hand:** Grant checks each payment in the Stripe dashboard and runs `scripts/grant_pass.py --email <customer email>` (the email is locked to the buyer's YardViz sign-in, and is easier to find in the dashboard than the order id), or `--order <client reference id>` when he has it. `passes.grant()` marks the order paid (a conditional write, so it can't be applied twice), sets `pass_until` on the user, and the script emails the homeowner.
- **Confirm on return (added December 17):** `/pass.html` sends Stripe's `session_id` to `POST /api/pass/confirm`. The API fetches that Checkout Session from Stripe with YardViz's own restricted key (Checkout Sessions: read, stored as the SecureString `/yardviz/stripe-secret-key`) and calls `passes.grant()` only if Stripe reports it `complete` and `paid` and its `client_reference_id` is an order this user started. Otherwise, or if no key is set, the user is marked pending (`pass_pending_at`), which only changes the message, and Grant unlocks by hand.
- **Stage B, automatic (later):** a webhook on `checkout.session.completed` covers buyers who close the tab before returning; it calls the same `passes.grant()`.
- **The return page proves nothing by itself.** Anyone can open `/pass.html` with any `session_id`; only Stripe's answer, fetched server-side with our key, turns a pass on.
- **What the pass does now:** the daily limit becomes `passDesignsPerDay` (10) instead of `dailyDesignsPerUser` (3) until `pass_until`. The site-wide daily cap still applies. Price, days and limit are CDK context (`passPriceLabel`, `passDays`, `passDesignsPerDay`); the price label must match the Stripe product.
- **Refunds** are done in Stripe; `grant_pass.py --revoke` ends the pass. Terms promise a full refund within 7 days.

## Consequences

- No card data touches YardViz; the Privacy Policy and Terms now name Stripe and the refund policy.
- Buyers wait for a manual switch-on (promised within one business day). Pass emails only reach unverified addresses once SES has production access.
- Pass holders still count toward the site-wide cap of 20 designs a day; raise `dailyDesignsTotal` as sales grow.
- Venmo and PayPal aren't offered. If many buyers ask, add PayPal Checkout as a second button; `passes.grant()` stays the single way a pass turns on.

## Addendum: straight to checkout after sign-in (December 26, 2026)

A visitor who chose the Pass was told "Then you'll go to checkout", but the emailed link opened the design page with no
mention of the Pass. On a finished design, the Pass button sent visitors up to a separate "Save this design" form.

- `POST /api/auth/start` accepts `next: "pass"` (the only value it knows) and keeps it on the account as `login_next`.
  It lives on the server because the link is often opened in another browser or app. A later sign-in without it clears it,
  and using the link removes it.
- `GET /api/auth/verify` then redirects to `/design.html#pass`, or to `#pass=<design id>` when the link also saved a
  trial design. The page shows that design and opens checkout. Its address becomes `#d=<design id>`, so Back from Stripe
  returns to the design and doesn't start checkout again.
- Asking to buy within a minute of asking for a link sends no second email. The link already sent goes to checkout.
- The Pass card on a design has its own email box for visitors without an account.

Nobody is charged by following the link: it opens Stripe's page, where the buyer still has to pay.
