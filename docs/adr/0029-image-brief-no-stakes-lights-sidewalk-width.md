# ADR-0029: The image brief stops inviting stakes and lights, and protects the sidewalk and short walks

Date: December 23, 2026
Status: Accepted

## Context

The first California native design of the sample home (December 23, v24.3) passed the
quality review but had five problems:

1. Both bare young street trees gained wooden stakes and ties.
2. Two path lights appeared, though lighting wasn't asked for.
3. The public sidewalk shrank to about a third of its width while the curb strip grew.
4. The short walk from the driveway along the house to the front door was planted over.
5. A shrub covered the neighbor's gas meter at the left edge.

Causes:
- The keep checklist told Gemini to keep "street trees with their stakes and ties".
  Naming stakes put stakes on trees that had none.
- `ADD_ONLY_LANDSCAPING` listed "low path lights" as landscaping that could be added,
  and the review counted them as landscaping.
- The photo check answered `entry_walk: none` and didn't offer the walk as a keep item,
  so nothing in the brief named that walk.
- The review's checks for the sidewalk, the walk and meters weren't specific enough
  to catch these.
- A retry named only the first problem found.

## Decision

- **Trees:** the keep checklist says every existing tree, street trees included, stays
  exactly as it is, "with nothing added to it". The word "stake" no longer appears in
  the image brief.
- **Lights:** "Add no lights unless lighting is one of those features." The review
  counts lights, lamps, tree stakes, ties and guards as added objects unless lighting
  was asked for.
- **Paving:**
  - The checklist names "the public sidewalk at its full width in the same place".
  - It also names every walk to the door, "including a short walk from the driveway
    along the house".
  - The curb strip keeps its current width.
  - Planner zones never include the sidewalk, driveway, curb or any walk.
- **Review:**
  - `paving_preserved` fails if the sidewalk is narrower, wider or moved.
  - `entry_clear` first lists every walk to the door, including one off the driveway.
  - `outside_preserved` requires utility meters and boxes to stay uncovered.
- **Retry:** the one retry lists every failed check, not only the first.
- **Photo check:** a paved walk from the driveway along the house counts as a walk,
  and "Front walk" is offered as a keep item when there is one.

## Consequences

- More designs may take the second render when the review is stricter. That costs
  about 6 cents more each, up to about 17 cents per design.
- Prompt wording can't guarantee pixels. If this home still loses sidewalk width after
  this change, the next step is to restore the original's paving pixels in auto
  designs, as the marked-area route already does.
