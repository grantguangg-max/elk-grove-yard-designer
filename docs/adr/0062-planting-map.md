# 0062: A planting map from the homeowner's own measurements

A friend of Grant's who does commercial gardening suggested a 2D map with each plant's place and the distance between plants. It also helps with the City's
rebate application, which asks for a sketch with measurements, the place of every plant and a legend.

## The photo doesn't set the distances

Grant has no measured yard to test on, so the idea was tested on thousands of made-up yards of known size, "photographed" with a virtual phone. Turning the
photo's outlines into a map with two tape measurements put things about 2 ft from their real place, and 1 in 10 more than 5 ft off. That was with outlines
8 pixels off in a 1,600 pixel photo and flat ground. Uneven ground made it worse, and measuring a few more points hardly helped. Too loose to dig by.

## Decision

- The homeowner types about five tape measurements: yard width, house to sidewalk, driveway, walk, and any lawn that stays. Things that stay can be added.
- `web/plantmap.js` places the plants in the browser. Full-grown circles don't overlap, stay in the beds and keep clear of the house. Tall plants go near
  the house and low ones near the sidewalk, unless the plan says where a plant goes. Small plants may grow under a tree, clear of the trunk.
- Two views of the same spots. The picture shows a house, textured ground and drawn plants with numbers, a scale and legends, because Grant preferred that
  look, from the friend's example, to plain circles. The dig plan has circles, distances and a table to measure by.
- `web/plantpics.js` draws everything in code from our plant list's kinds and colors. It is our own drawing, not a copy of the example. The house is a
  stand-in. Trees wider than 9 ft are drawn at 9 ft with a dotted ring for the rest, or they would hide the yard.
- Path lights and boulders show only when the plan has them, at suggested spots. The ground's look follows the plan's words and changes no amount.
- If some plants don't fit, they move closer, down to 85% of the full spacing, and may lean over the edge of a bed. Then fitting them in comes before tall and low. If they still don't fit, the legend says how many to buy instead.
- The size of the measured beds goes to the plan API (`?beds=`), so the shopping list, the mulch and the coverage worksheet use the same quantities.
  The measurements themselves stay in the visitor's browser.
- On a screen narrower than the map, both views open on the stretch with the most plants, not on the driveway, and a line says to swipe for the rest.
- No model call and no cost.

## Limits

- Front yards only, with straight edges and a straight walk. Back and side yards, curves and slopes aren't drawn.
- It is a suggested layout. Groups can sit differently than in the picture, and the page says so.
- The price and the rebate's lawn area still come from the photo.
- A map isn't kept when the visitor changes to another browser or device. (Changed by [0072](0072-plants-as-they-grow.md): the measurements are saved with the design.)
- Checked on made-up yards only, never against a real yard. Whether homeowners find the five measurements easy is unknown.

## Follow-up: the map follows the picture (v29.9)

Grant looked at the sample plan and said the map doesn't match the design. It didn't: plants went by a few words in the shopping list ("main bed,
front"), the sample's made-up measurements put the walk 9 ft from the driveway instead of 2 ft, and the strip by the street, where most of the creeping
sage is, wasn't on the map at all.

- When a Pass holder has typed measurements, the small model that outlines yards looks at the finished picture once and boxes each plant, the doors, the
  walk, the sidewalk, the curb and boulders (`services/app/map_spots.py`). The boxes are saved with the design. It costs about half a cent, about a cent from January 2027; at most
  10 a day for a person and 100 a day in total. If it fails or the quota is used, the map goes by the plan's words, as before.
- `fromPicture()` in `web/plantmap.js` turns a box into a place: a door is about 7 ft high, which gives the scale and the eye's height; the ground between
  the house and the sidewalk is stretched to the measured depth; left and right are counted from the walk or the garage. The typed measurements still set every distance.
- One plant goes to every spot the picture has for its kind, and the rest stay close by. If that leaves plants out, fewer spots of each kind are kept.
- The strip between the sidewalk and the street can be measured too. Only plants up to 3 ft high go there. Seed shows where its flowers are in the picture.
- What stays can be a shrub, a tree or something flat.

What still can't match: the list fills the beds at full-grown size, so the map has more and larger plants than a picture of a young garden; the house is a
stand-in; walks and beds are straight; plants the picture shows but the list doesn't have aren't on the map. A photo taken from the side makes left and right
less exact. The sample's boxes were marked by hand.

### First test on real designs, and what it changed

Four of Grant's saved front yards, 4 looks, 1.53 cents (about 0.4 cents a look; Google's price doubles on January 1). Of 51 plant boxes 42 were right, 7 wrong
and 2 unclear, and some kinds in the picture were missed. One yard didn't use its picture at all, because plants hid the sidewalk. Since then:

- The model gets the photo from before as well, so it can tell an old shrub from a new plant and find a hidden sidewalk. Each plant on the list comes with a few
  words on how it looks, because the model doesn't know every cultivar by name.
- Without a sidewalk box, the curb gives the distance to the house, and without a curb a usual phone lens does. That is rougher: on the sample yard plants came out
  up to about 5 ft off with the lens alone, about 1 ft with the curb.
- A photo from the side has a slanting sidewalk, so the model gives the height of its edge at both ends.
- Boxes much taller than the plant gets, and boxes on or past the driveway, are left out. A plant without room at its spot stays on its side of the walk.
- A fountain, seat walls, a patio and a fire pit that the design has are drawn where the picture has them and take ground from the plants. If one can't be
  placed, or the list has a second ground such as decomposed granite, the legend says so.
- A second round on the same four yards, 1.94 cents: 47 boxes, 41 right, 1 wrong, 5 unclear, and no old shrub was taken for a new plant. All four sidewalks, the fountain and
  both walls were found. Four kinds were still missed. It showed two faults that are fixed: low poppies were left out as "too tall", and a walk box with a side branch
  moved everything 2.4 ft, so a wall stood across the walk. Now a wide walk box counts only with its edge away from the driveway, and nothing is built across a walk.
- A plant that wasn't found in the picture goes to the back, and the legend says that it wasn't found.
- Number tags look for a free spot in any direction and don't slide onto the sidewalk.

## Follow-up: finding the map

Grant looked for "Draw my map" on a plan that already had its map: the form folds away under "Change my measurements", and the map is 3 to 4 screens down. The sample plan shows a
map without the form too. Now the design page has
"Draw my planting map" next to "Open my project plan" (front yards, with a Pass), the plan's top bar has the same link, the sample says where the form is, and a plan without a
map says why. Under a drawn map a button says "Change measurements and redraw". A front yard with a name of its own ("Main yard") gets a map too.

## Follow-up: one number to buy

A test of the live form found the list saying 7 dwarf olives and the map's legend saying "buy 6": the list counts by square feet, the map knows the shape of the beds. Now the
page tells the server how many of each plant fit (`fit` in the plan's address), and the list, its tips and the rebate worksheet use that number. It can only lower a quantity, nothing is
saved, and the picture isn't looked at again. The card says what the square feet alone would give. A plant that doesn't fit at all leaves the list, and the page names it.
The form names an empty box, says when the driveway is as wide as the yard, and says how to measure to the walk.

The total isn't the sum of the rounded lines; the page says so already.

## Follow-up: made for a phone

Grant expects most visitors on a phone. There the map used to open at a readable size, so only part of the yard was in view. Now a map narrower than 620 px opens with the whole
yard, with the words and numbers drawn again about twice as large. Numbers that large don't fit on every plant, so each kind shows at least once and its other groups where there is
room. "Close-up", or a tap on a spot, shows the full-size map with every number and distance, at that spot; another tap goes back. The dig plan works the same way. A wide screen and
the printed page keep the full map.

Each question in the form has a small drawing of a yard from above with the line to measure in orange. It follows the driveway's side and the walk. One drawing per question was chosen
over one large drawing that changes with the focused box: on a phone the large one is off the screen, or the keyboard leaves no room for it.
