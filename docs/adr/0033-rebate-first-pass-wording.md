# ADR-0033: Offer the Project Pass as rebate help until February 28, 2027

Date: December 26, 2026
Status: Accepted

## Context

Free yard designs are easy to find. Help with the City of Sacramento lawn rebate paperwork is not, and applications close
February 28, 2027. Grant chose to lead with homeowners applying for it until then.

Rereading the City's pages on December 26 also found facts the site had wrong or left out. The calculator took the full
rebate off the whole project cost, but the City pays back only certain materials and at most $800 of licensed C-27 labor.

## Decision

- **Pass wording.** Until the deadline, the homepage price card, the Pass card on a design that replaces lawn, and the
  rebate page's City of Sacramento answer offer the $29 Pass first as help preparing an application. The price is unchanged.
- **No overpromising.** The wording says who qualifies, that the City decides, and what the homeowner still does. The Pass
  drafts the plant coverage worksheet. It doesn't make the City's measured plan sketch.
- **It ends by itself.** Both wordings are in the page. `app.js`, `design.js` and `rebate.js` compare the date with the end
  of February 28 in Pacific time and show the general wording after it. Without JavaScript the general wording shows.
- **Calculator.** It asks for covered materials and licensed labor, counts labor up to $800, and shows the smallest of
  $2.50 per square foot, $5,000 and those costs. "Possible cost after the rebate" is gone.
- **Facts.** The rebate page, the paid plans and the help chat list what isn't covered, the lower dead-lawn rate, the plan
  sketch, the final inspection and the limited funds.

## Consequences

- If the City extends or changes the program, update the dates in the three scripts, `plan.js`, `home-plan.js`,
  `followups.py` and the chat facts together.
- The sample plan still shows a yard with no lawn, so its banner keeps the general wording until the example is replaced.

Sources: the City's grass conversion page, its terms and conditions, its FAQs and its landscape plan sketch.
