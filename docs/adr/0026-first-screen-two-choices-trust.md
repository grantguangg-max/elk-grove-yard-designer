# ADR-0026: Homepage first screen, two choices on the result, trust fixes, landscaper page

Date: December 22, 2026
Status: Accepted

## Context

An outside review of the live site (desktop 1440 × 900 and a 390 px phone) found:

- The first "Design my yard free" button sat about 1,500 px down the desktop
  homepage. On phones, the first button jumped to a second, identical button.
- On the result page, "Get quotes" sat about 3,700 px down on a phone.
- A $15,000–$34,000 ballpark on a $5,000–$15,000 budget was called "within or
  near your budget": the estimate only counted as over budget when its *low* end
  was above the budget.
- The rebate calculator showed a $2,000 City of Sacramento figure even after the
  visitor picked Sacramento County Water Agency, and the result page's rebate
  headline read as if every homeowner qualified.
- The sample plan's shopping list was 503 px wide on a 390 px phone.
- "Try the sample yard" stopped working once the day's designs were used.
- "For landscapers" linked to one email line in the footer band.

## Decision

- **Homepage:** a two-column hero on desktop (copy and both buttons on the left,
  the before/after slider on the right; stacked on phones with the buttons first).
  Headline "See your dream yard before you spend a dollar."; the lead says
  "a YardViz landscape design" (the site presents designs as YardViz designs).
  Every button goes straight to the design page. The nav's main button is
  "Design my yard free"; "Sign in" is a plain link. On phones a bottom bar keeps
  the button one tap away once the hero buttons scroll off, hidden at the closing
  call to action; the help button becomes a compact circle above it (with an
  accessible name). A style picked on the slider is carried to the design form
  (`/design.html?style=…`) and wins over last time's style.
- **Result page:** the ballpark moves into its own card right under the design,
  followed by "What's next for this yard?" with two cards: **I'll do it myself**
  (Project Pass: plan, shopping list, rebate preparation; "Get my plan — $29", or
  "Open my project plan" for Pass holders) and **I want professional help**
  ("Get free quotes" opens the quote form, which stays closed until then; guests
  are asked to save first). The separate Pass cards are gone. A new browser event,
  `pro_choice_clicked`, sits beside `pass_offer_clicked`, so the admin funnel shows
  which way people lean.
- **Budget (v24.1, the launch plan's release test):** `estimate.budget_fit` compares
  the range with the budget's ceiling: "within" (the high end fits: "Fits your
  budget"), "partial" (the low end is under: "Only $10,000 – $15,000 of this range
  fits … the high end is about $8,000 over"), "edge" (the low end equals the
  ceiling: "Only the lowest estimate fits") or "over" (the minimum gap: "Over your
  budget … by at least $1,000"). Anything but "within" counts as over budget, so the
  plan suggests a first phase and "Redesign this to fit my budget" is offered. Older
  designs get the same comparison when loaded. The sample plan now has this line and
  a priced first phase.
- **Rebate:** the calculator shows figures only after "City of Sacramento" is
  picked, and explains why otherwise. The result page headline starts "If your
  water comes from the City of Sacramento". After the City's February 28, 2027
  deadline (v24.1), the result page drops the rebate offer, the calculator shows no
  figures and the plan page says the deadline has passed. The rebate page's
  deadline was a day early (start of Feb 28) and now ends with Feb 28.
- **Quotes (v24.1):** the timeline is a choice ("Choose one"), not preset to
  "1-3 months", on both quote forms, and the API requires one of the four answers.
- **Plan pages:** on phones (screen only, not print), tables with a header row
  become cards, each value labeled with its column.
- **Sample yard:** when no designs are left, the page offers the finished sample
  plan (`/plan.html#sample`) instead, which never uses a design.
- **Failed designs:** their error page has "Remove this from my designs", so they can be
  deleted like any other design.
- **Landscapers:** `/landscapers.html` explains what a quote request includes
  (with a sample), how it works, who can join (CSLB C-27), the free founding-
  partner pilot and no commission, with an email sign-up. Pricing after the pilot is
  left unset on purpose (v24.1): the privacy page says personal information isn't
  sold, so any per-request fee waits for a review with California counsel. Linked from the nav, the closing band and the footer, and listed
  in the sitemap.

## Consequences

- Desktop: the first button is about 510 px down (was about 1,500 px). Phone
  result page: "Get free quotes" is about 1,850 px down (was about 3,700 px).
- Sign-up for landscapers stays email-based until there are enough of them to
  need a portal.
- No fee for landscapers is described. Before any fee: counsel review, then update
  the privacy page, the landscaper page and the help chat together.
