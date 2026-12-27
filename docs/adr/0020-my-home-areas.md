# ADR-0020: My home: areas that connect

Date: December 22, 2026
Status: Accepted

## Context

A design was one photo of a "front" or "back" yard. Homes have more than that:
side yards (mostly narrow utility corridors in Sacramento tract homes), parkway
strips, pool areas, and areas that connect, like a front yard that wraps into a
side yard. Designing them separately gave each its own plants and materials, so
two connected areas looked like two different gardens.

## Decision

One "My home" per account, made quietly with the first design.

- **Record:** `HOME#<id>` {owner, name, areas: {<area id>: {kind, label, versions, pick}}, next_later}.
  Area ids are the kind (`front`, `back`, `left`, `right`, `strip`) or
  `other-<slug>` for an area the homeowner names. Designs keep `home_id` and
  `area_id`; variants and plant edits stay in their area. The user item points to
  its home (`home_id`), so a landscaper account with many homes can come later
  without changing designs.
- **Picks:** the first finished design of an area becomes its pick (the worker,
  conditional write); the homeowner can star another version
  (`POST /api/home/pick`). The picks are what the whole-home plan (v21) will use.
- **Connections by kind:** side yards meet the front and the back; the strip meets
  the front. No editor for connections yet.
- **Matching ("Match my Front yard", on by default):** when the new area connects to
  an area with a pick, the design request carries `match`. The planner gets that
  design's style, plants and materials and is told to repeat them and continue them
  where the areas meet; Gemini gets the picked design as a reference image ("use the
  same plants, mulch, edging and path material; don't copy its layout"). Pass
  holders also get the matched plants added to their own plant choices. If the
  source design is gone, the design goes ahead unmatched.
- **Side yards:** a use (utility, path with narrow plantings, dog run, edibles or
  storage) with its own brief, a standing side-yard rule (clear 3 ft path end to
  end, gate usable, no turf, nothing tall at windows), keep items that aren't in the
  photo check (AC unit, side gate, trash bins, hose bib, meters), turf unticked by
  default, a lower cost rate (0.75 of the yard rate; strips 0.85). A dog run adds
  "avoid plants toxic to pets".
- **Next-area card:** shown only on an area's pick, below the plan: front, then
  back, then the sides. "Later" hides it until the next pick. Guests don't see it.
- **Guests:** no home until they save; saving adopts their designs into the home.
- **Not now:** one photo covering two areas (corner lots). The photo check counts how
  often a photo shows a side yard too (`photo_two_areas`), so we can decide with data.
- **Counts:** next_area_shown, next_area_clicked, match_used, plant_change and
  photo_two_areas appear under the admin funnel.

## Consequences

- Two extra GetItems per design (home and, when matching, the source design) and
  one BatchGetItem per result page for the picks.
- Matching depends on Gemini following a reference image; the review doesn't check
  that the plants match. The plan and shopping list do name the same plants.
- Area names are free text (2-40 characters) and become part of the brief.

## Addendum (v20.1): plan answers that run out of room

The first named-area design failed with `JSONDecodeError`: the planner's indented
JSON hit its 2,000-token limit (path as its own zone, turf, two removals, four
"avoid" items). Now: 4,000 tokens and compact JSON; Bedrock's `stopReason`
`max_tokens` raises `ai.Truncated` instead of a parse error; a cut-off or
unreadable plan gets one more try asking for shorter fields before the design
fails; and each plan, retry and shopping-list answer logs its length
(`model_answer`, out_tokens vs limit) so we can see how close designs get. The
review answer's limit went from 700 to 1,200 tokens and the shopping list's from
1,200 to 2,500.
