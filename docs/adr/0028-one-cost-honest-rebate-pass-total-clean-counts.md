# ADR-0028: One set of costs, an honest rebate line, a Pass total, and counts without the founder

Date: December 22, 2026
Status: Accepted

## Context

A third launch review of v24.1 found:

1. **Costs that disagreed.** The plan's phasing quoted the model's own dollar
   figures, which didn't match the estimate on the same page. The plant list and
   the shopping list included a young orange tree the design kept ("existing tree
   retained"), so the homeowner was told to buy a plant they already had.
2. **A rebate line that promised too much.** The result page said the rebate "may
   pay up to $X" for every design that replaced grass, even when the design had a
   moderate-water plant or artificial turf. On phones, the rebate page's sticky
   banner kept saying "City customers: up to $5,000" after a County or other
   customer picked their provider.
3. **An open-ended Pass.** 10 designs a day for 30 days (up to 300 renders) for $29
   is a cost risk.
4. **Phone first screen.** The lead and fine print pushed the before/after below the
   fold; the 768px nav wrapped.
5. **Unclear conversion numbers**, mixed with the founder's own testing.

## Decision

**Costs.** The plan prompt asks for new plants only and phasing "in words only: no
dollar amounts". For designs made before this, `plan.public_analysis` marks a plant
named next to "existing", "retained", "keep" or similar in the zones as
`existing`, and `plan.strip_amounts` removes prices from the phasing; the result
page, the printable plan and the shared page all use it. Kept plants show "Already
in your yard" with no quantity and stay off the shopping list (`_names`), including
lists saved earlier. A homeowner's own chosen plant is never marked kept.

**Rebate line.** `plan.rebate_status` gives one of three states, with no model call:
`met` only when the full City checks ran on a saved shopping list; `changes` when a
check already fails (a plant that isn't very low or low water, artificial turf, or a
saved list short on coverage or count), naming the changes; otherwise `unchecked`,
which keeps the conditional wording ("if the design meets the City's rules"). The
rebate page's phone banner follows the provider: County "rebate paused · design
free anyway", other providers "Check your provider's rebate", and a notice after
the City's deadline.

**Pass total.** A new Pass includes 60 designs over 30 days, up to 10 a day
(`PASS_TOTAL_DESIGNS`, `pass_designs_left` on the user). Every design made while the
Pass has designs left uses one; when they're used up, the free 3 a day remain.
Extending a running Pass adds 60. A Pass bought before this has no
`pass_designs_left` and keeps 10 a day with no total, as sold. The home page,
terms, design page, pass page, email and help chat say "up to 60 designs over 30
days (up to 10 a day)".

**Phone and copy.** A shorter lead; the "No email. No credit card." line sits beside
the buttons on wide screens and under the slider on phones; "How it works" and
"What you get" leave the nav between 721 and 1040px. The landscaper page leads with
"See the yard, the design and the budget before your first call." The quote form
lists exactly what each landscaper receives, and each listed partner links to its
CSLB license lookup.

**Counts.** New daily counts: `home_cta_clicked` (browser), `photo_checked`,
`design_done`, `design_retried` (needed a second render), `design_failed`
(failed or rejected) and `quote_requested`. A device opts out with
`design.html?internal=on` (cookie `yv_internal=1`, one year; `?internal=off` undoes
it). Requests from that device aren't counted; an account seen signed in on it is
listed in `CONFIG#internal`, so its counts stay out from any device; its designs
carry `internal: true`, which the worker honors; and a Stripe test purchase by it
isn't counted as `pass_paid`.

## Consequences

- The estimate is the only source of dollar figures on a design.
- The rebate line can say "requirements met" only after the full checks; a free
  design without a list stays conditional.
- The Pass's worst case drops from about 300 designs to 60 (plus the free 3 a day).
  Older Passes are honored until they end.
- Logs and the admin design list still show the founder's designs; only the funnel
  counts leave them out. Removing an account from `CONFIG#internal` is a manual edit.
- Deferred: an on-site landscaper sign-up form, choosing recipients one by one with
  consent per landscaper (no partners yet), and "redesign to meet the rebate rules".
