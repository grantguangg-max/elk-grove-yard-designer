# 0076: One cost everywhere after measuring

After a homeowner measured the yard, the project plan followed the tape (ADR-0066) and every other page kept the photo's numbers. ChatGPT's test of the live
site found $9,000-$24,500 on the design page and $14,500-$37,000 on the plan of the same yard. The plan explained it, but someone who goes back to the design
sees two prices. Grant approved the change on December 30, 2026.

## Decision

- Once the measurements are saved with a design, its page, the list of saved designs, the whole-home plan, quote requests and a shared page use the measured
  cost, grass and rebate figures. They all ask one function, `costed()` in `services/app/plan.py`.
- The design page says "Updated using your measurements" and keeps the photo's range next to it.
- The saved estimate isn't changed. The measured one is worked out each time, so new measurements or a corrected rate can't leave an old number behind.
- The server works out the size of the beds itself, with the same sum as the map (`yard_beds()`). A test compares the two on 181 yards.
- The map also knows when fewer full-grown plants fit than the square feet suggest. That count is now kept with the measurements, so the whole-home shopping
  list and the rebate check on the design page don't ask for more plants than the plan does.
- Quote requests and shared pages show the total square feet of the beds and the cost, never the distances typed in. The privacy page now says so.
- "Redesign this to fit my budget" makes a lighter design for the photo's size. It isn't offered when only the measured cost is over the budget.

## Counts

The dashboard counted openings of the plan, but not of the tools in it. It now also counts yards measured, rebate packs opened and phone guides opened, once a
day per person. Samples and Grant's own devices are left out.

## Limits

- The measured cost still uses placeholder rates. It is more consistent, not more exact.
- A new version of a design starts without measurements, as before, so it shows the photo's numbers until the yard is measured for it.
- A whole-home plan can mix a measured front yard with other areas sized from photos. It says which ones were measured.
