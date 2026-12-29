# 0045: The yard ends at the lot line

After ADR-0043 a sloped yard was drawn again. Nothing new stood in front of the house on the right, but the outline still ran on to that house
(asking the model to stop there changed nothing), so the size was too high; the bed on the left ran to the edge of the photo; and a thin
concrete strip that nobody asked for passed the check.

- The outline question also asks for a box around this home and around each neighboring house. `area.trim_to_lot` cuts the yard in code: halfway
  between the two houses, 4 to 10 ft from this one, along a line that follows the photo's perspective on level ground. On a slope that line
  leaves a bit too much. The strip past the driveway, away from the front door, is left out when the houses stand within 16 ft. A side without a
  visible neighbor isn't cut. These numbers are our own.
- What was cut off is saved as "next_ground" and measured: more than 6% of it changed breaks a must-pass rule. Two drawings with plants next door
  measured 14% and 17%, two without 0%. One yard only. When the model leaves that lawn out by itself, the piece
  past the driveway is taken from the boxes.
- Saved outlines are asked for again once (`AREA_VERSION` 4).
- The brief asks for a plain cut edge between bed and lawn, and `compose._strip` looks for a long, narrow, bright band where the yard
  was. The reviewer model, asked directly, didn't see the strip. It measures 0.233 of the photo's width there and at most 0.047 in 11 others,
  8 of them without any new paving; more than 0.08 fails. Not measured when a path or patio was asked for, or when the strip is dark.

Drawn once more with this: the sloped yard passed (97, 740 sq ft, nothing new next door, no strip). A yard with a short walk that asked for a
new one did not (84): the walk ended in front of the window beside the door, and the check failed it for other reasons. The brief now says how
far across the photo the door is and that the new walk joins the short one below it. That is not tried on a drawing, and nothing measures it.
