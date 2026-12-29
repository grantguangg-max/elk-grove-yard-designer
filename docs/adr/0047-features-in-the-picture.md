# 0047: What was asked for is in the picture, or not in the price

A live design was asked for a fire pit and a patio. Both were in the plan and in the cost ($4,000 to $13,000 of $13,500 to $35,000), neither was
in the picture, and it scored 97.

- The open question (`worker.look`) now lists where it sees a fire pit, a patio or sitting area, chairs or a table, and raised beds. It always
  gets the same list, so it isn't told what was asked for. A new shade tree was already asked about.
- One that was asked for and isn't seen breaks a must-pass rule (`features_missing`). The next drawing gets it as something to add. Still at
  most three drawings.
- If the best picture still lacks it, it leaves the cost (`estimate.without`, saved as `features_out`), the materials and the choices listed
  above the picture. The plan says that the picture shows the area without it, and the note above the picture says so too.
- Lights, artificial turf and drip lines are not checked: too small, too much like lawn, or under the mulch.
- No answer about a feature counts as seen.

Also changed: the size. Since ADR-0043 the photo check's size wins when the outline measures more than 1.5 times as much, because outlines ran on
next door. Outlines that were cut at the lot line (ADR-0045) now keep their measured size: the same live yard measured 790 sq ft, the founder
typed 800, and the page offered 270 to 360. One yard only.

Tried on 17 saved pictures, twice each, with the same answers both times. It was right about the live design (both missing). It took a fountain
and a curved seat wall for a fire pit in two $30k+ samples, and saying what a fire pit is didn't help (4 of 4 answers), so that is left out again:
next to a curved stone seat wall a missing fire pit can still go unnoticed. An empty old concrete slab doesn't count as
somewhere to sit, which is what is wanted when seating was asked for. No saved picture has a real fire pit, and only one yard has raised beds. A picture that would have passed can now take a second or third drawing.
