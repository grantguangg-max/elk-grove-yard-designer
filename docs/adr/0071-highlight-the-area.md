# 0071: Highlight the area in a photo with little ground

After ADR-0070 some photos still got a no. Grant: "they can highlight the area to draw."

## Decision

- The photo check has one more question, `open_ground`: was the photo taken outdoors, and does it show any ground where a bed could be made, even a small piece and
  even if it is paved? When that is so and the photo would have been refused, the answer is "ask" with `needs_area`.
- This covers home yards that fill under a quarter of the frame, workplaces with a small strip, and paved places such as a patio, courtyard or parking lot.
- The visitor paints the area with the marking tool we already have. The page says that the design may not look right and uses one design. The API makes no design
  from such a photo without the yes and the painted area.
- What they paint is what changes, also paving and plants. Everything else is the photo's own pixels, put back by the code.
- The planner sees the photo with the area shaded, and the drawing brief says that paving inside it comes out. The automatic outlines aren't used.
- The size is typed, not guessed: the price follows it, and one photo can't tell how big a painted patch is.
- As in ADR-0070: one drawing, a "may not be accurate" note, and no rebate figures. The cost line says that taking out paving or lawn isn't included.

## Still a no

Indoor photos, close-ups of people or things, balconies, roofs, public roads, screenshots and drawings. Highlighting can't help there: our plan is plants in the ground
for Sacramento weather, with outdoor prices, so the plant list and the cost would be wrong wherever they paint.

## Limits

- The new question and a drawing on paving haven't been tried on real photos yet.
- Tall plants are cut off a little above the painted area, because everything outside it is the photo.
- Two counts on the admin page: how often we asked for a highlight, and how often a design was made from one.
