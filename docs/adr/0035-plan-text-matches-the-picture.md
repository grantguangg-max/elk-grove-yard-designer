# ADR-0035: The written plan matches the picture and the shopping list

Status: draft, v27.1. Found on the first design made on the live v27.

## Problems

1. Fifteen new manzanitas were marked "Already in your yard" and left off the shopping list. The rule looked for a word
   like "keep" within 30 characters of a plant's name, and matched "keep existing shrubs visible: 6 Pacific Mist manzanita".
2. The plan said the path starts at the driveway. The picture shows it starting at the sidewalk.
3. Toyon was listed, but no planting area said where it goes or how many to buy.
4. Long planting areas were cut off in the middle of a word.

## Decisions

- **Kept plants.** Only words that belong to the plant itself count, and a number right before its name means plants to buy.
  The mark saved with older designs is worked out again when the design is shown. A saved shopping list that was made without
  such a plant is made once more, the next time a Pass holder opens it (one text request, no drawing).
- **Path.** When the review sees the drawn path start somewhere else, the plan no longer names a start and points to the
  picture. The review's own answer isn't written in the plan: asked twice about one drawing, it named two different starts.
  This is only for new designs, because older ones didn't save what the review saw.
- **Plants without a place.** The planner is told to give every plant a place and a number. A plant that still has none is
  taken off the list before the drawing. The homeowner's own choices always stay.
- **Length.** Areas may be longer (700 characters), and are cut between words.
