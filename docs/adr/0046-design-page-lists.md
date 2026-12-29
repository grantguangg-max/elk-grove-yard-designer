# 0046: Lists on the design page that close, and fit the yard

**Find a plant.** The list closed only when the search box lost focus. A "Show only" button opens it without focusing the box, so it stayed open
until a plant was picked. Now a press anywhere else, Escape, or a second press on the box closes it, and so does turning the last filter off with
nothing typed. A press on the box opens the list. `web/plants.js` does this for all three places that use the search.

**Features you'd like.** The same eight features were offered for every yard, so a front yard was offered a fire pit. `whyNot` in `web/design.js`
now decides per feature:

- Wrong kind of yard: no fire pit in a front yard; no fire pit, patio or shade tree in a side yard. Back yards and named areas offer everything.
- Already in the photo: a good walk to the front door, or a fire pit, raised beds, artificial turf, a large tree or garden lights among the things
  the photo check names. The photo check can be wrong, so the page says what was left out and "Show them anyway" brings it back.
- No room: a fire pit under 300 sq ft and a patio under 150, by the high end of the photo's estimate. These numbers are our own.

Correcting the part of the home changes the list. A feature that disappears is unticked, so it can't add to the cost unseen, and is ticked again
if the visitor goes back. Changing an earlier design keeps offering what that design had. The server still accepts every feature.

Not fixed here: a feature that was asked for but isn't in the finished picture still counts in the cost, and nothing checks for it.
