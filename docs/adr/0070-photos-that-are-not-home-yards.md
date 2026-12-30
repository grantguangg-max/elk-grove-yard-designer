# 0070: Photos that aren't home yards

A friend of Grant's tried a photo of her workplace and got "This photo doesn't look like a yard". Grant: "I wonder if we can loose the rule, and ask
if the user would like to continue, notify the design may not look right, and a quota will be deducted."

## Decision

- The photo check has one more question, `other_ground`: was the photo taken outdoors, and does it show ground that could be planted? If yes, the answer is
  "ask" instead of "reject". Indoor photos, close-ups, paved streets and screenshots still get a no, and so does a photo where that ground
  fills under a quarter of the frame (since ADR-0071 that one can be highlighted). A no costs the visitor nothing.
- The page asks before anything is made: the design may not look right and uses one design. The API makes no design from such a photo without that yes
  (`anyway`), so an old page or a direct call can't skip the question.
- The yes is saved with the design's choices as `not_home`, so a new version, a budget version and a plant change carry it too.
- One drawing, not up to three. These photos often fail our picture check, which is written for houses, and each drawing costs money. This makes the limit
  on cost stricter, never looser. The daily limits are unchanged.
- The design page, the printable plan, a shared page, the "design is ready" email and a quote request to landscapers say that it may not be accurate.
- The cost stays, marked as a rough guess: the rates are for home yards. The lawn rebate figures are left out (`estimate.grass_sqft` answers 0).
- The design stays out of My home and isn't matched to the visitor's own yard.

## Limits

- The model decides what is a home yard and what is ground to plant. That wording hasn't been tried on real photos yet; tests use made-up answers.
- The planner still looks at every photo. When it says "not a yard" about a photo that the first check took for a home, the design is refused
  as before, and that design is used up.
- Counts on the admin page: "Photo wasn't a home yard, asked first" and "Continued with a photo that isn't a home yard".
