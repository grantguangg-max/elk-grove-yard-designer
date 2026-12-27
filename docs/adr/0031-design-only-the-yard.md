# ADR-0031: Use the design only on the yard, and stop working against ourselves

Date: December 23, 2026
Status: Accepted. The mixing (`compose.yard_only`) was replaced in v26 by [ADR-0032](0032-show-the-picture-as-drawn.md).

## Context

A review of the engine against the ten designs then in the account:

- 7 of 10 needed a second render. None of those 7 passed after it, and in 5 of the 7
  the first picture was still the better one.
- **The plan asked for things the review rejects.** The style settings suggested "a black
  metal garden arbor", "a stone birdbath" and "a concrete seat wall with a wood bench top"
  as focal points. The image brief said to add no structures, and the review failed any it
  found. Four designs have one. Gemini was doing what our plan said.
- **The second render was blind.** It started again from the photo with the same plan, and
  was told about "a previous attempt" it couldn't see.
- **False alarms.** The review failed walks that were clear because plants grew beside them.
- **Gemini redraws everything.** Sky, windows, sidewalk and the neighbour's side came back
  slightly different, and fixes so far treated one symptom at a time (ADR-0030).
- Kept plants were pasted back with the strip of old lawn inside their loose outline,
  which left a green patch in every new bed of the sample home.
- The planner described a curb strip that one home doesn't have.
- One tract home was estimated at 3,100 sq ft, so its cost read $50,500 to $118,000.
- The browser rounded each side of the photo to a multiple of 64, a rule from an earlier
  image model. A 16:9 phone photo was stretched by almost 4%.

## Decision

- **`compose.yard_only`** (automatic designs): find what really changed, keep the patches
  that touch the yard outlines saved with the photo (ADR-0018), and use the photo
  everywhere else. The photo's own paving (ADR-0030) and the kept plants, without old
  lawn, are taken out of the design. The worker asks for the outlines itself when the
  design page didn't.
- **A moved scene is rendered again**, never mixed: more than 3.5% off, 3% zoom, or more
  than 35% of the paving covered. If the second one moved too, the picture is shown as
  Gemini drew it, with a note.
- **No objects nobody asked for.** Focal points are plants or stone. `clean_plan` takes
  arbors, birdbaths, benches, lights and the like out of a plan, unless a chosen feature
  or the homeowner's note asks for them.
- **Measured facts beat opinions.** After `yard_only`, the paving and neighbours are the
  photo's own pixels, and so are walks that were found, so those checks pass by definition.
- **The second render fixes the first.** When the only problems are things to remove or
  clear, Gemini gets its own first picture and a short list. Anything else (house changed,
  weak style, moved scene) starts over from the photo.
- An error on the second render keeps the first picture instead of failing the design.
- The planner gets the list of yard areas. Front yards are measured against known sizes
  (garage door 16 ft) and capped at 2,000 sq ft unless confidence is high.
- The browser keeps the photo's shape.
- New admin count: "Second renders that fixed the problem".

## Checked

On nine real designs (their stored pictures, the original photos and the real outlines):
the one broken collage is flagged as moved; the other eight get a full sidewalk, the
photo's own house and sky, and keep their planting, including a new tree in front of the
house. Results hold with 10% more brightness, softer focus, and a small zoom and shift.

Not checked here: live Gemini output with the new brief, and how often the touch-up works.
The admin count is there to measure that.

## Consequences

- Fewer second renders should bring the usual cost per design closer to one render.
- A yard area the outlines miss stays as in the photo, even if the plan mentions it.
  "Mark the area myself" covers that.
- Plants no longer lean over the sidewalk or driveway; they stop at its edge.
- About a second more work per render in the worker.

## Tuning the engine: a fixed test set

Running more designs doesn't teach the image model anything: it keeps no memory between
calls, and Google's tuning service doesn't list an image-generating model (December 2026).
What we can tune is the brief, the plan, the checks and the compositing.

`scripts/run_test_set.py` runs one folder of photos through the whole engine from a laptop:
no deploy, no Pass designs, no counts. Each photo keeps the same style and the same saved
photo facts, so two runs differ only by the engine. `--against` shows an earlier run beside
the new one. A change is kept when more designs pass and no photo gets worse.

## Revision (v25.2, December 23, 2026): what the first test set showed

Eight photos, live: 7 passed, 3 needed a second render, 2 of those were fixed. Looking at
the pictures told a different story from the score:

- **A real phone photo failed badly and still passed the review.** It has a strong blue
  cast. Gemini took the cast out, so 92% of the picture "changed", the yard-only step gave
  up, and the kept plants were pasted on as blue ghosts. No paving was found at all, because
  no concrete looked gray. Now `match_colour` fits the design to the photo's light first (one
  line per channel, on everything but the yard), and `paving.without_cast` takes the street's
  colour as the cast before looking for paving.
- **A moved scene** kept a strip of the photo along one side from being lined up. It is now
  shown exactly as Gemini drew it.
- **Lawn in a tree's shade** was taken for concrete and stayed. Paving is no longer accepted
  well inside a lawn's outline.
- **Plants on the end of a driveway** showed in front of the garage door once the driveway
  was put back. Anything whose foot is on the photo's paving is taken out.
- **A new tree lost its crown**: its trunk matched the fence behind it. Leaves just above
  the planting now belong to it.
- **A curb strip that doesn't exist** was planned again, and Gemini moved the sidewalk to
  make room. Such zones are removed, and the brief says the sidewalk runs along the curb.
- **Five homes were all "1,000 sq ft"**: the prompt named 500 to 1,500 as usual. The model now
  gives width, depth and share, and the code multiplies.
- Sky beside a new tree came along as a pale patch: sky that is still sky isn't a change.
- The review's "realistic" check now names what it missed here: see-through plants, patches in
  another light, a trunk without a crown, plants growing out of a driveway, two sidewalks.

The test set keeps Gemini's own pictures (`raw/`), so changes to the compositing can be tried
again without paying for new ones. AI-made houses are easier than real photos: keep real
ones in the set.

## Revision (v25.3, December 23, 2026): measure the yard, name things, no soft edges

The second test-set run fixed what the first one showed on all seven front yards. What it
showed next:

- **Yard sizes were now far too small** (a bare lot of about 1,300 sq ft called 240), so its
  cost would have been too low by about five times. Models are poor at this number whatever
  the question. `area.ground_sqft` measures instead: the outline call also returns the garage
  door (or front door), whose real size gives feet per pixel at the house; its foot and a
  phone's height give the horizon; then every pixel of ground has a known size. The form
  replaces the first estimate with it unless the homeowner typed a number. No door in view:
  the photo check's estimate stays. Expect about 20% either way on a level lot, more on a slope.
- **Example labels were copied word for word** from the outline prompt, so a side yard's raised
  beds became a "bed under the front window" and the planner believed it. The prompt has no
  examples now, and equal names get "(left)", "(middle)", "(right)".
- **Curb strips** are recognised by place (a yard area in front of the others, with the sidewalk
  between them), not by name.
- **Soft strips at the photo's sides:** a 2 px shift uncovered an edge, which was filled from the
  photo and faded. It is now filled with the design's own mirrored edge.
- **Side yards:** raised beds, walls and equipment stay where they are. This one still fails:
  Gemini redraws the scene, and the design is shown with a note.

## Revision (v25.4, December 23, 2026): the joins, and an empty answer

The v25.3 run on eight photos: all seven front yards passed and look right, two of them after a
second render. Yard sizes from the doors Gemini found were within about 10% of the ones from doors
marked by hand, except the brown ranch, where a piece of lawn had been missed. What was left:

- **An empty answer.** Gemini returned no picture and no reason (`NO_IMAGE`) for the side yard. It is
  now asked once more. If that fails too, the homeowner is told to try again or use another angle,
  and no alarm email is sent: it isn't an outage.
- **Curb strips looked trimmed with a ruler**, because the photo's sidewalk was put back over the
  tops of the plants in front of it. Leaves and flowers may now cover up to 40% of the paving behind
  them (at most 20 px) and hang over a side edge a little. Mulch and stone may not, so a strip never
  gets wider, and narrow walks stay clear.
- **Black blotches among new flowers** were the shadow under a kept hedge, brought along by its loose
  outline. Where the photo is only dark and the design isn't, the design wins.
- **Boulders cut in half at the driveway:** Gemini drew them on the driveway. The brief now keeps
  boulders, shrubs and edging inside the beds.
- **A missed piece of lawn** beside the driveway stayed as it was and wasn't counted in the size. The
  outline prompt now asks for every separate piece.

Checked by putting the pictures of the last two test runs and nine older designs together again. The
prompt changes and the second request can only be tested live.

## Revision (v25.5, December 23, 2026): side yards line up, the strip gets plants

The v25.4 run: all seven front yards passed again. By eye, three things the review had let through,
and one it was wrong to fail:

- **Side and back yards.** Gemini keeps the scene but tilts the camera (12% in this run), so the
  design failed as "moved" twice. `align.match_to(wide=True)` now looks up to 16% away. `agreement()`
  compares the edges where the two pictures overlap: 0.31 to 0.42 for three of four real side-yard
  pictures, 0.18 at most for pictures of other scenes, so 0.25 is the cut-off. The light is usually different too,
  so these are shown as drawn and lined up, never mixed with the photo (mixing left patches on the
  walls and patio). The bottom or top edge this uncovers is the design's own mirrored edge.
- **A bare curb strip.** The plan had no zone for the strip and the picture showed plain mulch. When
  the photo has a strip and the plan forgot it, the brief now asks for low plants there.
- **Tall shrubs in the strip** hid the front walk. Nothing in the strip may be over 18 inches.
- **The neighbor's lawn was planted.** v25.4 asked for "every separate piece" and got the one next
  door. Ground in front of another house is now left out.
- **Yard sizes** moved by up to a third between two runs of the same photo, because the far edge of
  an outline counts for a lot. The range shown is now 25% either way instead of 20%.
