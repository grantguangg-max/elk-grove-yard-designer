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
- The rebate page, the landscaper page and the sample plan still use the old sample yard. This replaces ADR-0040 and ADR-0041 on the sample page.
- The live planner still allows no seat wall or fountain, so the $30k+ line says a visitor's own design won't include them yet. Remove that
  sentence once it does.
