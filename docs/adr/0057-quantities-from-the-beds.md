# 0057: Plant quantities from the size of the beds

A friend of Grant's who does commercial gardening said the plan needs quantities and spacing people can plant from. The text model picked the quantities, and
it likes groups of 5 to 9 whatever the yard. In nine saved designs the plants would cover about 12% to 106% of the yard when full grown. The City of
Sacramento's rebate asks for 60% of the converted lawn.

## Decision

`services/app/quantities.py` works out the numbers. No extra model call.

- **Beds.** The part of the yard the estimate prices, less for a lighter change (the estimate's own factor), without the ground that features take.
- **Quantity.** The model still says which plants there are more of. Code scales the numbers so that full-grown plants cover 70% of the beds. Plants set
  their full width apart in rows cover 79%, so 70% leaves room at the edges.
- **Spacing** is the full-grown width, center to center, from `plants.psv` when the plant is on it.
- Trees, vines, lawn plugs, seed and big pots keep the plan's number. Agaves and other succulents are accents: at most one per 100 sq ft of beds.
- **Mulch** in cubic yards is for the same beds.
- **One number everywhere.** The shopping list, the coverage worksheet, the rebate line and the whole-home plan use it. The plan's own words no longer say
  "7 Cleveland sage" or "2 ft apart", on the free page as well, where that number was often wrong.
- It is worked out when a plan is shown. The model's answer stays saved as it was, so older designs get the new numbers and going back needs no data change.

## The cost estimate

The price doesn't change, and doesn't need to. `estimate.py` prices by the square foot, so a large yard's price already grew with its size, while its plant
list didn't. Checked for every style, change level and lawn choice at 300, 1,000 and 2,880 sq ft, half 1 gallon and half 5 gallon plants: planted by a
professional, with mulch, they take at most 48% of the low end of "Planting, mulch and materials". That uses $25 to $45 for a small shrub (HomeGuide,
December 2026), $50 to $90 for a 5 gallon one (our guess) and $60 to $120 for a cubic yard of mulch (HomeGuide says $35 to $70). `tests/test_v292.py`
fails if the quantities or the rates move enough to break this. A design of only very small plants, 1 ft wide, could still cost more than the low end.

## What this doesn't do

- The size comes from the photo or the homeowner, so it can be off. The plan says so, and says to measure before buying.
- It spreads the plants over all beds together. Which bed gets how many waits for the planting map.
- The picture isn't drawn from these numbers. A large yard now lists far more plants than one can count in the picture.
- Plants that stay in a bed aren't subtracted, and the features' sizes are planning guesses.
- The rebate check for 60% now passes for most designs that use only low-water plants, because the list is made to fill the beds.
