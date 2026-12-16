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
