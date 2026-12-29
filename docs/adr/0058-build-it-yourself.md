# 0058: "Build it yourself" on the printable plan

Grant wants the Project Pass to help people who do the work themselves: material options, instructions and tips, next to the quantities. A friend who does
commercial gardening sent notes in Chinese on a planting map, edging and walkways. Those notes call their own figures concept references, and some of them
disagree with each other, so every figure here was checked against U.S. sources.

## Decision

- A new part of the plan page, `web/howto.js`: the order of work, path materials with what 10 ft takes, how to build a path, edging materials, and tips.
- Fixed text. No model call, so nothing is invented and nothing costs more. A material the plan names gets the mark "In your plan".
- The path parts show only when the design has a new path. The rebate and lawn steps show only when it replaces grass.
- The first step is to wait for the City. Removing the lawn before approval can cost the homeowner the rebate.
- No prices: costs come only from `estimate.py`.

## Figures and sources (checked December 29, 2026)

| Figure | Source | Friend's notes |
| --- | --- | --- |
| Path 3 ft wide, 4 ft for two people | Lowe's, paver walkway | 90-120 cm for one, 150-180 cm for two |
| Base 4 to 6 in under a walkway, compacted in layers of 3 to 4 in, slope 1% to 2% | Unilock, base preparation | 10-15 cm, 1-2% |
| Sand 1 in under pavers | Lowe's | 2-3 cm |
| Decomposed granite: dig 4 in, 2 in base, 2 in granite | Earth Stone & Rock | not covered |
| Gravel path: dig 4 in, 2.5 in crushed stone, fabric, gravel | This Old House | not covered |
| Stepping stones 24 in wide, 1.5 in thick, 3 to 6 in apart | This Old House | not covered |
| Edging about 4 in high; top level with the path or about 0.5 in above soil | University of Michigan detail, SiteOne | 5-10 cm in one picture, 10-20 cm in another |
| Stakes every 18 to 24 in for some edging; others allow up to 4 ft | SiteOne, University of Michigan detail | 30-50 cm |
| Cover a lawn: 1-2 in compost, cardboard, 4-6 in wood chips; how long grass takes to die | UC Master Gardeners of Sacramento County | not covered |
| Hole twice as wide, 2 in less deep, nothing added; mulch 2 to 4 in | UC Marin Master Gardeners | not covered |
| Mulch 6 in from trunks; fabric under rock | UC IPM | fabric under all gravel |
| 811: free, two working days, white marks | USA North 811 | "check for pipes" |

The effort words ("Easiest", "A few weekends"), the 10% spare and the tips on bulk orders and buying plants last are our own judgment.

## Left out for now

Lighting, drainage pipes, resin-bound paving, outdoor tile, railroad ties, poured concrete and driveways. They are rare do-it-yourself jobs, or need a
professional.
