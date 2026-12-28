# ADR-0042: The sample yard's $5,000-$15,000 pictures show what that budget buys

Status: draft. Continues ADR-0040 and ADR-0041.

- "$5k-15k" used to show the home page examples. They have walls, an arbor, boulders, big pots and new trees that its estimate
  doesn't include, so they looked richer than the $15,000-$30,000 pictures, which only show what their estimate covers.
- It now has its own pictures: new low plants and a simple walk on about 500 of the 550 sq ft. Both shrubs by the porch stay.
  Path lights and the patio start at $15,000. All four ballparks fit $5,000 to $15,000; Modern is priced as a refresh, with fewer
  kinds of plants, because it costs more per square foot.
- The home page, the rebate page and the landscaper page keep their pictures: no budget is shown with them there.
- `scripts/make_budget_examples.py mid` made them (8 drawings, about 35 cents). The first try was used in every style, unedited. The
  score failed all four at 80 to 85, mostly because of the walk that was asked for (`entry_clear`).
- The plant lists name what the pictures show. In Modern the plan's red yucca was drawn as New Zealand flax, so the list says flax.
