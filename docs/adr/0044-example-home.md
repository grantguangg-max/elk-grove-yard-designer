# 0044: One example home, four styles, four budgets

The sample yard had no lawn, and one design per style for every budget (ADR-0040 and 0041 added smaller and bigger ones). Grant found the new
pictures "missing the wow effect" and asked to see the difference between budgets.

- The sample page and the homepage now use an invented two-story stucco home with a patchy lawn. It is an "example" home, never a "real" one.
- Every style has four pictures: one new bed (under $5k), new planting (to $15k), planting with a walk, tree and lights (to $30k), and stone
  walls with a fountain on top of that ($30k+). `scripts/make_home_budgets.py` made them with the real engine; the $5k-15k ones for three
  styles are earlier test designs of the same photo. All were picked by eye, and some did not pass the site's own review.
- The strip to the right of the driveway may be the neighbor's, so it was put back from the original photo in every picture. They are touched up:
  never call them unedited.
- The ballparks come from the site's own estimate of what each picture shows. Walls and a fountain aren't on the form. They add
  $4,900 to $15,200: about 45 ft of stone seat wall, 1.5 ft high ($3,400 to $10,200), and a stone fountain ($1,500 to $5,000), from
  published prices in December 2026 and our own guess at the wall length.
- The page says what a picture shows that its price leaves out: a green lawn, and the boulders and table in one native picture.
- The rebate page, the landscaper page and the sample plan kept the old sample yard until December 29 (see below). This replaces ADR-0040 and ADR-0041 on the sample page.
- The live planner still allows no seat wall or fountain, so the $30k+ line says a visitor's own design won't include them yet. Remove that
  sentence once it does.

## Follow-up: the sample plan shows the same home

Grant saw that the sample plan had another house than the homepage. It now shows the homepage's native design at $15k-30k, and everything in it is for that yard: the words, seven plants, the
list, the ballpark, the rebate figures and the map. `scripts/make_sample_plan.py` builds it with the site's own code, so the numbers follow the rules, and a test fails when they no longer do. The tape
measurements are made up from the photo's proportions, and the places on the map were read from the picture by eye. The boulders and the little table in the picture are not in the price, and the plan says so.

It showed two faults that real plans had too. "Decomposed granite mulch" in the beds made the guide pick a decomposed granite path for a flagstone walk. And with seven or more plants the printed list
pushed its materials onto another page, so such a list now prints four plants across.

The rebate page and the landscaper page now show this home and this design too, also when their links are shared. The sample quote request has the same size, budget and plants as the sample plan. The rebate page
no longer says "a real front yard": this home is an example. The old pictures stay in `web/examples/`, because earlier shares can still point to them.
