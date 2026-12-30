# 0074: "Plant my yard", a guide for the phone

The dig plan is a table with every plant's distances. Outside, with a pot in one hand, a table is hard to follow.

## Decision

- `plant.html` shows one plant at a time: its photo, two distances in feet and inches (from the left edge and from the house), a small map with the two
  lines, and "Placed". Trees come first, then the widest plants, each kind from left to right.
- The spots come from the same code as the dig plan (`layout()` in `web/plantmap.js`), so the two can't disagree. The distance to the nearest plant that
  is already placed is a check on the tape.
- It is about setting out pots, not digging. The last screen says to look from the street, call 811, and wait for the City before removing grass.
- What is placed is kept in that phone's browser only. If the yard is measured again and spots move, those start over.
- The sample is open to everyone at `/plant.html#sample`, linked from the homepage.
- No camera, no GPS: a phone's GPS is several feet off, too much for plants 2 ft apart.

## Limits

- Front yards with a measured map only. It needs a connection to open.
- Not tried outside with a real tape yet.
