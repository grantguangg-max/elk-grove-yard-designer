# ADR-0023: Result page, value first

Date: December 22, 2026
Status: Accepted

## Context

A walk-through on a phone (390 px wide) found the result page about 5,000 px
long. The ballpark cost and the lawn rebate, the two things that make the
Project Pass worth $29, started about 2,600 px down. The "Design your back yard"
card sat above the Pass offer, quotes (our referral business) were last, and the
action row had five buttons of equal weight. The rebate line linked to the rebate
information page instead of the Pass, and the locked shopping-list preview sat in
a separate table inside the Pass card, away from the plants it was about.

## Decision

Reorder the page around one main action and the plan's value:

1. The before and after, then **Try another version** as the one primary button,
   with **More** (a disclosure list, not a pop-up) holding Change my choices,
   Share, Rename this view and Delete this design.
2. **Your plan at a glance**: the summary; the ballpark cost with the budget line
   and "fit my budget"; the **rebate offer** ("Replacing about 492 sq ft of grass?
   The City may pay up to $1,230 back", "Get my rebate pack · $29"; Pass holders
   get "Open my rebate pack"; the deadline shows only until February 28, 2027);
   and the plants, each with a locked "how many" bar for people the Pass is
   offered to. Where things go, materials, care and the cost breakdown are folded
   under one "details" line.
3. A shorter Pass card that leads with outcomes (shopping list, rebate pack, your
   own plants and the whole-home plan, 10 designs a day), then quotes ("Ready to
   hire? Get free quotes"), then My home.

Both Pass buttons share one path: a guest is sent to save the design first (the
Pass belongs to an account), everyone else goes to Stripe checkout. The rebate
offer counts `rebate_offer_seen` and `rebate_offer_clicked` (browser events)
beside the existing Pass offer counts, so the admin funnel can compare the two
offers.

## Consequences

- The phone page is about 3,900 px instead of 5,050, and the cost, rebate and
  plants are seen before the Pass offer.
- Every control kept its id, so saving, sharing, quotes, plant swaps, picks and
  deleting behave as before; a test checks that every element the page script
  uses exists, and that the sections appear in this order.
- The rebate amount is still an estimate for City of Sacramento water customers;
  the copy says "may" and names who qualifies, as before.

## Addendum: after the first free design (December 26, 2026)

A visitor without an account has one design a day, so their first result page opened with "Try another version" and
"Redesign this to fit my budget" both switched off, and the "Save this design" form came before the cost, the plants and
the Pass.

- When the free trial design is used, "Save this design" takes the place of "Try another version" and goes to the form.
  The budget button is hidden and one line says how to get a budget version.
- The form moves below the plan, so visitors see the cost, the two ways forward and the plants before they are asked
  to save.
- Signed-in homeowners see the page as before. The daily limits are unchanged.
