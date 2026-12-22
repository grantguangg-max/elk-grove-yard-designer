# ADR-0011: A fixed keep checklist, a hidden-areas rule, a stricter review, and designer rules

- **Status:** Accepted
- **Date:** 2026-12-15
- **Decider:** Grant Guan

## Context

Manual tests on a real Elk Grove front yard (December 15) showed three things:

- **Gemini quietly changes things it was not told to keep.** With a short keep list, the porch window came out a different size in each style. With a full checklist (windows and panes, garage panels, sidewalk joints, the cracked curb, street-tree stakes), a pixel comparison after alignment showed no changes outside the yard in any of the four styles.
- **Removing plants that hide the house makes Gemini invent what was behind them.** In the original, a shrub covers the lower half of a porch window; every style that removed it drew a different window. One result still removed the shrub despite the instruction.
- **Plain prompts give builder-basic results.** Asking for one focal point, layered planting in drifts, about three years of growth and better materials produced designs worth showing.

Until now, the brief depended on Claude remembering what to keep, and the review only checked "house preserved".

## Decision

- **Fixed keep checklist in code** (`STANDARD_KEEP`), added to every brief: the house in detail; paving including joints and cracks; everything outside the lot, including street trees and their stakes; the camera and the light. Claude's per-photo `preserve` list and the homeowner's keep items are added after it.
- **Hidden-areas rule.** The plan lists `screening_plants` (existing plants that hide part of the house). The brief names them and says they stay, trimmed at most, never removed or made shorter. When none are listed, a general version of the rule is used.
- **Stricter review.** Claude now checks separately: house (window and door sizes and panes, garage panels, colours), `hidden_revealed`, paving (and that no planting spills onto it), and things outside the lot. Any failure triggers the one retry, with a firmer instruction that names that specific problem. Missing keys count as passing, so older answers still work.
- **Designer rules** (`DESIGN_RULES`):
  - one focal point, sized to the budget (under $5,000 or "refresh" means plants, boulders and mulch only)
  - layers, with nothing taller than the window sills in front of windows
  - drifts of 5 to 9 of each plant
  - plants about three years after planting (the results page says so)
- **Local plants.** Each style has a `palette` of plants commonly sold at Sacramento-area garden centers (checked December 2026). The plan avoids plants that are invasive in California and drops lantana from the family style, because it is toxic to pets.

## Consequences

- **Good:** fewer quiet changes; no invented house parts; results closer to what the home page shows; plants homeowners can actually buy.
- **Bad / trade-offs:** longer prompts (a little more cost per call); the stricter review may trigger the retry more often (about $0.05 extra when it does); focal points add hardscape that the estimate does not price yet.
- **Still prompt-level:** Gemini can still ignore instructions. The only guarantee is pixel-level protection (copying the original outside the yard area), which is planned separately.

## Addendum (v16.1, December 21, 2026): garages

A design on a photo with an **open** garage (car inside) came back with a raised planter
and trees built across the garage opening, plus shutters and a reshaped second floor, and
the review passed it. The brief protected "the garage door with its panels", which an open
garage doesn't have, and listed vehicles only under "outside this lot".

- The brief now protects the garage as a garage: its door, or the open doorway and
  everything inside it, with the driveway still running into it and nothing in front of
  it. Vehicles are protected wherever they are. The house item now names floors and
  forbids added shutters, awnings or trim.
- The review first writes an inventory of the house in each image (floors, windows per
  floor, doors, garage open or closed, shutters), then compares. A new
  `garage_preserved` key must be true to pass, and the retry names the garage.
- The photo check warns when a garage door is open and asks for a retake.
- `scripts/review_design.py DESIGN_ID [--model ...]` re-runs the review on a finished
  design (read-only), to check the reviewer against real failures. The worker can use a
  separate review model through `REVIEW_MODEL_ID` (unset: the text model).
