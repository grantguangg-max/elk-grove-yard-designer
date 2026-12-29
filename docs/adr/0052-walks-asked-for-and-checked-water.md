# 0052: A walk that was asked for, and water ratings that were guessed

Both came from the first real designs of the site test.

**The walk.** A front-yard design with "Path or walkway" ticked scored 97 but failed two of three tries, and the page said the new walk wasn't
in the cost. It was, at $1,200 to $4,000. The check for a changed walk (v28) didn't ask whether a new one was wanted. Now it doesn't count when a new
walk to the door was asked for and is in the picture. A whole walk from the sidewalk still has to stay, and so does any walk nobody asked to change.

**The water.** A plant card said "very low water" for Lomandra, which our list rates moderate. The planner writes names in its own way ("Lomandra
'Breeze' (dwarf mat rush)"), the list didn't recognize them, and the card showed the planner's guess. `plants.rating` now reads the name without
its brackets, then the words in the brackets, then the kind of plant when every listed plant of that kind has the same rating. Anything else stays
unchecked, as before, and the rebate check says to look it up.
