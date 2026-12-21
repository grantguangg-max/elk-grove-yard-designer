# ADR-0016: Project Pass extras, offer placement and a first-party funnel

Date: 2026-12-22
Status: Accepted

## Context

The Pass sold "more designs a day", but free users rarely use their 3 a day, so
there was little reason to pay. The offer also appeared before anyone had seen a
design, and nothing showed where people dropped off between signing in and paying.

## Decision

- **The Pass sells the plan you can build.** For a Pass holder, each design gets:
  - a printable plan (`plan.html`, two Letter pages, "Print or save as PDF");
  - a DIY shopping list with quantities, pot sizes and mature widths;
  - a lawn rebate pack (grass replaced, possible City rebate, plant coverage, the City's steps);
  - full-size downloads (presigned links with `Content-Disposition: attachment`).
  The price stays $29 and the free plan stays 3 designs a day.
- **Shopping lists are written on demand, once.** `GET /api/designs/{id}/plan`
  (Pass only; 402 otherwise) asks Claude Haiku to turn the design's plan text into
  a structured list, keeps only plants that are in the plan, clamps the numbers,
  and saves the result on the design. Only buyers cost a model call, and older
  designs get lists too. Rebate figures are arithmetic, using the estimate's own
  lawn share.
- **The offer goes where the value is.** The design page no longer pitches the
  Pass before a photo; it appears under the result with a locked preview of the
  shopping list (first plant names, quantities hidden), trust badges, and again
  only when today's free designs are used up.
- **A first-party funnel, counts only.** `EVENT#<day>#<step>` counters for:
  sign-in link asked, signed in, first design, result viewed, Pass offer seen and
  clicked, checkout started, Pass bought. Server steps count where they happen;
  the three page steps come from `POST /api/event` with a fixed allowlist. A
  `SEEN#…` marker (hashed user key or address, 2-day TTL) counts each person
  once a day per step. Counters are kept 400 days. The admin dashboard shows the
  funnel for 7 and 30 days.

## Alternatives considered

- *Generating the list in the design worker for every design:* simpler data, but a
  model call for every free design that nobody pays for. Rejected for now.
- *A server-made PDF (a PDF library in a Lambda layer):* more weight and fonts to
  manage; the browser's print-to-PDF with a print stylesheet does the job.
- *Event analytics from a third party:* richer, but another tracker on every
  page, against the privacy promise.

## Consequences

- Quantities and coverage are AI-assisted estimates; the plan, terms and chat all
  say to check them before buying or applying.
- Page-reported steps undercount when blockers stop `fetch` to `/api/event`.
- The rebate steps on the plan mention the February 28, 2027 deadline; update
  `plan.js` and `chat_knowledge.md` when the City's program changes.

## Addendum (v15.1, December 21, 2026)

- **City rules in the rebate pack.** The plan now checks each design against the
  City's project rules (checked December 21, 2026 on cityofsacramento.gov): at
  least 60% plant coverage at maturity in the converted area, at least 5 plants,
  only very low or low water plants, no artificial turf. Coverage counts only
  eligible plants. The shopping list asks for botanical names (list version 2;
  older saved lists are regenerated once) and the plan drafts the City's plant
  coverage worksheet from them.
- **Fit my budget.** `POST /api/designs/{id}/variant` with `{"fitBudget": true}`
  makes a new version priced to the visitor's budget: same change level with the
  costliest features dropped first, then lighter change levels. It uses one of
  the day's designs, and the worker prompt favors mulch and groundcovers.
- **Public sample plan** at `/plan.html#sample`, from the static file
  `web/examples/sample-plan.json`, so visitors see what the Pass gives before they
  pay. It is generated with the same `plan.rebate()` code as real plans.
