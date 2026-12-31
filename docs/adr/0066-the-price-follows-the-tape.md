# 0066: The price follows the tape

After a homeowner measured the beds for the planting map (ADR-0062), the shopping list followed the tape and the ballpark cost didn't. The page said so (ADR-0064), but
a price that ignores the measurements is hard to trust: on one real yard the photo put the beds at 77 sq ft and the tape at over 600. Grant decided on December 29, 2026 that the price follows.

## Decision

- On the project plan, once the beds are measured, the planting line is **the measured beds x the style's rate**. The beds are the same number the shopping list uses: without the
  walk, the lawn that stays, what stays, and the ground of a patio, fountain, wall or fire pit, which have prices of their own.
- The rates, the features' prices and the smallest job don't change (`services/app/estimate.py`). The lighter-change factor (0.6 or 0.85) isn't used: it stands for plants that
  stay, and the tape already leaves those out.
- The grass that goes keeps its share of the yard, so it grows or shrinks with the beds, in the price and in the rebate pack alike.
- A seat wall keeps the length and price it was drawn with, and a feature the picture never got stays out of the price.
- The plan shows the photo's range next to the new one. Nothing is saved: the measurements stay in the browser. The design page, the whole-home plan and quote requests keep the photo's price.

## Limits

It is still a ballpark planning estimate with placeholder rates, not a bid. The share of grass is a guess from the lawn choice, also with a tape.

## Follow-up, December 30, 2026

The measurements are saved since 0072, and the other pages follow them since [0076](0076-one-cost-after-measuring.md). That replaces "The design page, the whole-home plan and
quote requests keep the photo's price" above.
