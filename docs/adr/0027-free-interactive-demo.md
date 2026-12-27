# ADR-0027: The sample yard becomes a free interactive demo

Date: December 22, 2026
Status: Accepted (replaces the "Try the sample yard" flow of ADR-0017)

## Context

"Try the sample yard" ran a real design on a stock photo: a photo check, a plan,
one or two renders and a review, about 8 to 17 cents each time, and it used one of
the visitor's free designs. Once the day's designs were gone, the button stopped
working, which a launch review flagged. The founder asked for a "fancy" demo that
costs as little as possible.

## Decision

`/demo.html` walks the sample yard from photo to plan with no model calls:

1. **The photo:** the sample photo, with the photo check's findings appearing one by
   one (from `samples/sample-yard.json`).
2. **Your choices:** the four style cards and the budget chips from the real form.
3. **The design:** the before/after slider (the home page's real YardViz designs of
   the same photo), a style switch, the ballpark (from the site's own estimate for
   that yard) with the same budget wording as the result page, plants typical of the
   style (from the checked plant list, with WUCOLS water use), and two ways on:
   "Design my yard free" (starting with the style picked) and the sample plan.

Content comes from `web/examples/demo.json`, built by `scripts/make_demo.py` from
`examples.json`, the sample check and `estimate.compute`. A test fails if the file
falls out of step, so rerun the script whenever the examples change. If the home
page examples move to a different photo, update the sample check facts too.

Every "Try a sample yard" link (home page, design page, old `#sample` links and
pins) goes to the demo. The `/api/sample` route stays for pages cached before this.
Three browser events measure it: `demo_started`, `demo_result_viewed`,
`demo_to_design`.

## Consequences

- No design is used and no model is called: the demo is static files and up to
  three event writes per visitor, so it's always available.
- The demo's plants are typical of each style, not read from the example images;
  the page says so. When the examples are replaced with new designs, their plant
  lists can be copied into `demo.json`.
- People who want to see the real flow on a photo that isn't theirs no longer can;
  the demo shows each step instead.
