# 0048: Features suggested from the photo

ADR-0046 leaves out what doesn't belong in a yard. The founder asked for more: a list that looks at the photo.

- The photo check, which runs on every upload anyway, also says a few facts: trees, seating, steps to the door, what covers the ground, and
  whether a side yard has a walk. `photo_check.feature_ideas` turns facts into ideas with fixed rules and fixed short reasons.
- First the model was asked for the ideas and the reasons itself. On 10 photos it suggested a shade tree and drip lines for 9 of them, with
  sentences of 12 to 22 words where 3 to 9 were asked for, many general and a few wrong. The same photo gave different results twice.
- Up to three come first, under "Suggested for your yard", with their reason. None is ticked, because each adds to the cost. The folded "More choices"
  line says how many ideas are inside.
- The rules of ADR-0046 still win over a suggestion. When the visitor corrects the part of the home, the suggestions go: they were about another yard.
- A feature whose low price is more than a quarter of the budget moves to the end, under "May not fit your budget", and isn't suggested. Today
  that is only so under $5,000: patio, turf, lighting and fire pit. The quarter is our own number. It can still be picked.
- Artificial turf is never suggested: it doesn't qualify for the lawn rebate.

Tried again with facts on 6 photos: every one got an idea, and 10 of 11 reasons were true. The false one called mulch beds with young plants bare
dirt, so the rule now also reads the summary and the things to keep. Trees behind the fence no longer count as already there.

The size limits (150, 300, 500 and 800 sq ft) are our own numbers.
