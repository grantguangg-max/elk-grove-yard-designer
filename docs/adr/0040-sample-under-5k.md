# ADR-0040: The sample yard shows what "Under $5k" buys

Status: draft. Changes ADR-0038, where the sample had one picture per style and the budget only changed the cost line.

- Each style has a second picture for "Under $5k": a smaller first phase of about 230 sq ft (the strip by the curb and the front
  of the bed), with the tall shrubs, the trees and all paving kept. `estimate.compute` prices it at $3,000 to $5,000, so the
  whole range fits. The other budgets show the full design. The page says which version it shows, with its own plants.
- The budget moved back next to the picture, under the styles, because the picture now follows it.
- This replaces the "lighter version" line. That version's low end fitted $5,000, but its high end ran to $12,000.
- `scripts/make_budget_examples.py` made the pictures with the real engine from the same photo (5 drawings, about 27 cents). One was
  changed afterwards: Modern had a pale slab below the porch that isn't in the photo, and those spots were put back from the
  photo. The score had passed it with 97, so look at every picture by eye before it goes on the site.
- Family lawn-lite keeps some of the old groundcover by the curb, also on a second try. Its text says so.
- The page says "about 230 of 550 sq ft" and that the tall shrubs and the ground behind them stay, because 230 beside 550 looked
  like a mistake. A rough check from the photo (flat-ground perspective, scaled to a 16-foot garage door) puts the new planting at
  about 185-345 sq ft in California native (so its area is now 270, at the same ballpark), 130-260 in Modern, 90-200 in Pollinator and 145-285 in Family. The pictures look
  fuller than that because the front of the bed is closest to the camera and the kept shrubs hide the ground behind them.
