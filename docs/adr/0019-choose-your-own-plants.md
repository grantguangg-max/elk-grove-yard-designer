# ADR-0019: Choose your own plants

Date: December 22, 2026
Status: Accepted

## Context

Project Pass holders asked to pick plants themselves, not only "the planner's
picks". Two risks come with that: a homeowner can pick a plant that won't do
well here or won't qualify for the lawn rebate, and an AI that is asked about
plants confidently invents facts. A competitor's seasonal views also made it
clear we'll need season facts for each plant later (four seasons, parked).

## Decision

A checked list of about 270 plants, searched in the browser, plus typed-in plants
checked once by AI and kept "unchecked" until an admin approves them.

- **The list** (`services/app/plants.psv`, 268 plants): water-wise plants (UC Davis
  Arboretum All-Stars and Sacramento nursery staples), popular thirsty plants people
  type (Japanese maple, hydrangea, boxwood, lawns) and trees people keep.
  - **Water use** comes from the WUCOLS IV database for Region 2 (Central Valley;
    Elk Grove and Sacramento are both in it), matched entry by entry and recorded in
    the last column. Only very low and low count toward the rebate; lawns, bedding
    annuals and fruit trees aren't rated (NR), two trees are "not appropriate" (NA).
  - **Invasive ratings** come from the Cal-IPC Inventory (high, moderate, limited, watch).
  - **Pet safety** says "non-toxic" or "toxic" only for plants on the ASPCA lists;
    the rest are "not checked". No guesses.
  - Season facts (evergreen or not, bloom months and color, fall color, berries and
    seed heads) for the four-seasons feature.
  `scripts/build_plants.py` writes `web/plants.json` (78 KB, 11 KB gzipped); a test
  fails if they drift apart.
- **The picker** (`web/plants.js`) is a WAI-ARIA combobox: matches as you type on
  common names, nicknames and botanical names, tolerates small typos, filter chips
  (Water-wise, Pet safe, Full sun, Shade), warnings for this yard (rebate, sun,
  invasive, pets). No server call, no cost. Up to 8 plants. Free users see it locked.
- **Typed-in plants:** "Not on our list? Check …" calls `POST /api/plants/check`
  (Pass only). Listed names are free. Anything new is asked once of Claude Haiku;
  the answer is saved as `PLANT#x-<slug>` (pending) and `PLANTQ#<what was typed>`,
  so the next person who types it costs nothing. AI facts are labeled "AI estimate"
  and AI water ratings never count toward the rebate. 20 lookups a day per person,
  200 in all. The admin "Typed plants" tab approves or rejects them; approved
  ones join the picker through one item, `PLANTS#APPROVED`.
- **In the design:** the chosen plants are stored on the design with their facts
  (a snapshot, so later list edits don't change old designs). The planner must use
  every one (in drifts, where sun and space suit them); the image brief carries a
  look description written from the checked facts ("shrub about 4 ft × 5 ft,
  gray-green leaves, lavender-blue whorls"). The plan's water badges now come from
  WUCOLS for any listed plant, which also corrects the rebate pack.
- **Change the plants** on a finished design (`POST /api/designs/{id}/plants`, Pass
  only, 1 design): up to 4 swaps and 4 additions. The worker edits the finished
  design image, not the photo, then pastes the finished design back outside the
  area it changed (the marked area, or where the design differs from the photo),
  and the original kept plants back as before. Same review and one retry. The plan
  keeps its wording with the plant names swapped.

## Consequences

- The list is data we maintain: adding a plant means one line in `plants.psv`,
  looked up in WUCOLS, Cal-IPC and ASPCA, then `build_plants.py`.
- WUCOLS sometimes disagrees with nursery tags (Pacific Mist manzanita and
  Lomandra 'Breeze' are moderate in Region 2). We follow WUCOLS, because the City's
  rebate does.
- An edit can only change what Gemini changes in the finished image. If it
  doesn't make the swap clearly, the review retries once with a firmer instruction.
- Cost: list searches are free; a typed lookup is one short Haiku call (well under
  a cent); a swap is one Gemini image, the same as any design.

## Addendum (v19.1, December 22, 2026): the way to the front door, and carried-over choices

A design with turf and boulders right in front of the porch steps passed review,
and an earlier design's entry path had come from the planner on its own. Nothing
asked for a proper approach to the door.

- **Photo check** reports `entry_walk`: none, narrow or good (front yards with a
  visible door). None or narrow pre-checks "Path or walkway" with a line saying it's
  a suggestion from the photo; the homeowner can untick it, and the estimate
  includes the path when it stays.
- **"Path or walkway"** now briefs a 4 ft entry walk from the sidewalk to the porch
  steps (or a wider landing from the driveway) in a material that suits the style;
  in a back yard, a path from the back door or patio into the garden.
- **A standing rule** in the planner's rules and every brief (and plant edits):
  never put boulders, turf, plants, planters or furniture on the walk, landing or
  steps. The review has a new key, `entry_clear`, that fails the design and drives
  the one retry. Older reviews without the key still pass.
- **Marked areas:** with "I'll choose the area" and a path wanted, the form says
  the path can only go where the homeowner painted.
- **Carried-over choices** are shown above the form ("From your last design: …"
  with "Clear these"). The last design's yard is remembered (`from_area`); a photo
  of the other yard doesn't inherit yard-specific features (patio, path, shade tree,
  vegetable beds, fire pit, artificial turf).
