# 0072: YardViz 2.0: design it, price it, plant it

Grant wanted YardViz to stand out from tools that only edit a picture, and chose the direction "design it, price it, build it" from a longer list by
ChatGPT. The parts built first are the ones that use what the site already knows and cost nothing per use: a clearer promise, the plants as they grow
(both here), a printable rebate pack (0073) and a phone guide for planting (0074).

## Decision

- The homepage says "See your new yard. Get the plan to plant it." It doesn't promise an exact cost or a map for every yard: costs are ballpark and the
  map works for front yards. "More than a pretty picture" now has the three steps, and says which are free and which come with the Pass.
- The planting map has four buttons: planting day, year 1, year 3 and full grown. Only the drawn width changes. Spots, numbers and quantities stay.
- Sizes are a rule of thumb and the page says so. Planting day is the pot's size. Perennials, grasses and groundcovers reach full width by year 3, as in
  [Purdue's "sleep, creep, leap"](https://purduelandscapereport.org/article/establishing-a-native-perennial-garden-understanding-the-sleep-creep-leap-pattern/).
  Shrubs (70% by year 3), succulents (75%) and trees (40%) take longer: those three shares are our own judgment, not measured or sourced.
- The map opens and prints full grown, because that is what the spacing is for.
- The tape measurements are now saved with the design (`POST /api/designs/{id}/yard`), so a map made on a laptop opens on the phone in the yard. Only
  the known numbers are stored, they go when the design goes, and the newest copy wins. A browser with older measurements of its own sends them the next
  time the plan is opened. The privacy page says so.

## Limits

- No model call, so no cost per use. The pictures of the design itself still show the grown garden.
- Whether homeowners care about the growth view is unknown.
