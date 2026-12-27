# ADR-0025: Keep the walks, add only landscaping, match only the same style

Date: December 22, 2026
Status: Accepted

## Context

Testing the homepage photo (an AI-generated "before" of a tired Elk Grove front
yard) through all four styles showed three problems:

1. Every design failed the quality review because a boulder or plants landed on
   the short walk from the front door to the driveway. Replacing the small shrub
   beside the walk added its outline, which overlapped the walk, to the area to
   redesign.
2. One design added a green utility box and a white post that were not in the
   photo. The brief listed "utility boxes and meters" among things to keep, and
   the matched view's design was sent as a reference image whose rule did not
   forbid copying objects.
3. All four styles came out alike. The photo was saved as a new view of the
   homeowner's own front yard with "Match my first view" on (the default), so
   every design was told to repeat the first view's California native plants,
   and the Pass plant picker received them too. Changing the style did not turn
   matching off.

The same tests also showed a bare gravel strip with a path to nowhere in the
curb strip, a "Modern low-maintenance" picture drifting to boulders and mixed
flowers, a Family lawn-lite design with no lawn, and vegetable beds named in the
plan but not drawn.

## Decision

- **Walks are kept pixel for pixel.** The outline request asks for a third kind,
  `walk`: walkways, landings and steps on the lot (not the driveway, sidewalk or
  street). Their outlines, pulled in 5 px so a loose outline keeps no lawn, join
  the keep mask in both routes and are cut out of a marked area. The brief names
  them, and the entry rule adds that every existing walk stays, in the same
  material, still connecting the door to the driveway and sidewalk; a new path
  goes beside them, never on top. Photos outlined before this are outlined again
  once (`area_v` 2) the next time a design needs their outlines.
- **Only landscaping is added.** The brief says to add only plants, mulch, rock,
  boulders, edging, paths, low path lights and the requested features, and no
  structures, equipment, posts, boxes, mailboxes, signs, fences, walls or
  furniture. The keep list says "any utility boxes and meters already in the
  photo". The review has a new key, `added_objects`, that fails a render (and
  triggers the one retry with a firm instruction); features the homeowner asked
  for are named as fine. Both reference rules say to take only plants and
  materials.
- **Matching follows the style.** In the page, picking a style different from the
  matched design turns the switch off and says why (turning it on again restores
  that style). The API also skips a match whose design has a different style and
  logs `match_skipped`, so an old cached page can't blend two styles.
- **Smaller fixes:** a curb-strip rule (low plants in mulch, never a path or bare
  gravel); a modern-style "avoid" line in the plan and the brief; every visible
  feature the homeowner asked for gets its own zone and is named as "must be
  clearly visible"; Family lawn-lite with "Replace all of it" is switched to
  "Replace part of it" (and blocked at submit if chosen again); "Clear these"
  refreshes the More choices summary.

## Consequences

- Two more review failure reasons can cost a second render on some designs
  (about $0.04 each). The cap of two renders is unchanged.
- The outline request returns a few more polygons; no extra model calls.
- Designs that keep matching on with the same style still copy plants and
  materials, as intended. A photo of a different property should have matching
  turned off; the help chat says so.
