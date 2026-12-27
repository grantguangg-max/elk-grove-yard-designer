# ADR-0032: Nano Banana 3, a brief written from the photo, and the picture shown as drawn

Date: December 23, 2026
Status: Accepted. Replaces the pasting in ADR-0030 and ADR-0031 for automatic designs.

## Context

- **Our own mixing made the visible flaws.** On one stucco house the model's pictures were clean. After
  our step that pasted parts of the photo back, the same pictures had a white patch in the sky, floating
  leaves, patches of old grass and a tree cut in half.
- **The reviewer missed large faults.** Claude passed four designs of that house with a hedge replaced or
  plants on the driveway.
- **General rules crowded out the design.** The brief had grown to about 1,400 words, nearly all of it
  rules written for some earlier photo.
- **A better model came out.** Nano Banana 3 costs about $0.034 per picture instead of $0.067 and answers in
  11 to 16 seconds. In 16 pictures of four sample homes, made with prompts written by hand for each photo,
  the house, the paving and the trees stayed where they were.
- **Back yards looked like front yards:** beds on both sides of a path to the door, and nowhere to sit.

## Decision

1. **Model:** `gemini-nano-banana-3` (`geminiModel` in `infra/cdk.json`). If the stable address doesn't
   know the model, the beta address is asked, and the one that worked is remembered.
2. **Brief:** Claude now names what this photo shows. Three new fields in the plan: `preserve` (every fixed
   thing by its look and place), `change_area` (the only ground that may change) and `picture` (what the
   artist should draw). The brief is these, plus what the homeowner chose and six short rules, in about
   a third of the words.
3. **The picture is shown as drawn.** For automatic designs nothing from the photo is pasted over it. It is
   lined up with the photo so the slider doesn't jump, and put back into the photo's own light.
4. **Code measures what may not change** (`compose.fidelity`): the lines outside the yard, solid patches on
   the paving, and kept plants that became something else. Clear measurements overrule the reviewer.
   When there is too little to measure, the reviewer decides.
5. **One second drawing at most.** If something can be taken away or put back, the model gets the first
   picture and the photo and fixes only that. If the scene or the house is wrong, it starts over.
6. **Back yards** get their own rule: a place to be outside, planting along the edges. The form offers a
   patio in one tap. It is never added without asking, because it raises the estimate.

A homeowner who paints the area still gets the photo back outside it: they drew that line themselves.

## How the limits were chosen

Measured on 32 saved pictures: 16 good ones from Nano Banana 3 and 16 from the earlier model.

| Measure | Good pictures | Pictures with that fault | Limit |
|---|---|---|---|
| Lines outside the yard (1 = same) | 0.81 to 1.00 | 0.25 to 0.53 (redrawn) | fails below 0.60 |
| Paving under a solid patch, share of the photo | up to 0.7% | 1.5% to 6.2% | fails above 1.2% |
| Smooth new concrete in the yard, share of the photo (v26.3, only when no path was asked for or planned) | up to 0.04% | 1.2% to 1.4% (a new walk) | fails above 0.3% |
| Lawn in the yard (v26.4, only when part or all of a lawn stays) | 0.15 to 0.66 with a lawn | up to 0.02 without one | fails below 0.06 |
| Garage door, lines (1 = same) and share that changed (v26.5) | 0.87 or more, up to 7% | 0.30 or less, 43% or more | in between, the reviewer decides |
| Old ground left in the yard (v26.1, only when no lawn stays) | up to 9% | 70% | fails above 35% |

The first version measured paving as a share of all paving. One house had its whole driveway planted over, and
because the street was in the photo, that was only 9%. A solid patch as a share of the photo catches it.

## v26.1: what the first real run showed

Four of four designs passed (a fifth never ran: the internet connection dropped). Two front yards and a side
yard were good. The back yard should not have passed: its middle was still bare dirt and a tree stood in front of
the glass door. Fixed:

- **The keep list was read one letter at a time** in three of the four briefs, because Claude sent one long text
  instead of a list. The planner is now asked for a list, and a text is split into one (`worker.as_list`).
- **The reviewer failed the back yard for its table and chairs**, which come with the patio that was asked for, so
  the second drawing took them out. It is now told what each feature looks like (`options.asked_objects`).
- **Ground left as it was** is measured in tiles, and the second drawing finishes it.
- **The planner gets the back yard rule too**: trees along the fence, and an open middle that is finished ground.
- A weed isn't a plant to keep, and only front yards talk about the curb.

## v26.2: what the second run showed

All three pictures were good, the back yard too: a finished open middle, trees by the fence, a clear door. It was still
marked "not passed", because the reviewer counted the chairs as added ("not requested, but acceptable"), even though
it had been told they were asked for.

- **The reviewer only names what was added, and the code decides** whether it is landscaping or part of something the
  homeowner asked for (`options.truly_added`). The same idea as the measurements: a model describes, code rules.
- When a street has no curb strip, the picture and the area to change no longer describe one either.
- A long phrase in the keep list ends at a comma, not in the middle of a word.

## v26.3: what four styles of one house showed

Two of four passed. The two that didn't were judged correctly: one replaced the kept shrubs, one covered the short walk
to the driveway. Two pictures had something the checks missed: a new concrete walk to the sidewalk, which nobody asked for
and the estimate doesn't include.

- **Cause:** the planner described the walk as running to the sidewalk, and the model drew what it read. The planner is now
  asked where each walk really ends, and the brief says that no walk is added unless one was asked for or planned.
- **New concrete is measured.** Colour isn't enough, because river rock, agaves and lavender are as gray. Concrete is also smooth.
- **The planner is told which plants stay.** It wasn't, so it planned new shrubs in their place, and the first picture often
  lost one. Bare soil and patchy lawn are no longer on the keep list.
- A kept plant also counts as gone when at least 70% of it changed colour and its lines no longer match (below 0.40).

## v26.4: what the first design on the live site showed

The test set replaced the whole lawn and asked for no path. The website's form, when a visitor only picks a style, sends "Replace part
of the lawn" and often a suggested path. That combination had never been tested, and the first live design got both wrong.

- **The whole lawn was gone.** "Established lawn" was on the keep list next to "replace part of it", and nothing said how much
  stays. Now the planner, the brief and the cost agree on half (`options.LAWN_STAYS`, `estimate.LAWN_SHARE`), the lawn is never on the
  keep list, and a picture without a lawn is drawn again.
- **The path was concrete, the plan said decomposed granite.** The planner now names the path's material in its own field
  (`new_path`) and the brief repeats it. Smooth concrete where a loose path was planned is measured and redrawn.
- **`run_test_set.py --website`** uses the form's own default choices.

## v26.5: a false alarm that made things worse

With the website's own choices both designs kept half the lawn and had the planned granite path. One still failed, rightly, because
a kept bush was replaced. But the reviewer also said that plants blocked the garage, which was clear. A garage problem means
starting over, so the second drawing lost the bush again instead of putting it back.

- **The garage door is measured.** When it and the driveway are clear, the reviewer is overruled, and its words don't go into the fix.
- **The outlines show whether the front walk reaches the sidewalk.** Asked nicely in v26.3, the planner still wrote "walk from sidewalk to
  porch". Now it is told, and such a phrase is dropped from the keep list (`area.walk_ends_early`).
- **Kept plants are described as they really look**, dry parts included. "Mature dark shrub" got a small dark shrub.

## v26.6: a tree in front of the bush, and the price of the lawn that stays

The stucco house lost its garage bush again in v26.5. The plan put a new redbud right in front of it, and the model drew the tree
instead of the bush. The tree half hid the garage door, so the door could not be measured, the reviewer called it blocked, and the
second drawing started over from the same plan.

- **The planner keeps new trees 10 feet to the side of kept plants** and is told where in the photo each one stands. If no such
  place is left, it plans no new tree. The brief says that every kept plant is still in full view.
- **A garage problem that comes with a lost plant is touched up**, not started over: the new tree goes and the old plant comes back.
- If the second drawing takes out a planned tree, the plant list still names it. The planning rule should make that rare.
- **The estimate prices only the part that is planted.** The lawn is taken to cover 60% of the yard. "Replace part" leaves half
  of it, so 70% of the yard is priced; "keep the lawn" prices 40%. The stucco house went from $6,000-14,500 to $5,000-11,500.
  Designs made before keep their saved range, and their cost lines still add up to it.

## v26.7: a tree that hides the bush, and a check that missed it

Two v26.6 designs of the stucco house, December 27. The bush was no longer replaced, but both had a redbud right in front of it that
hid more than half of it, and one of them passed. Both plans said that the tree stood 10 feet from the bush. The planner can't
judge that from a photo, and in that yard no such place exists.

- **The code decides whether a new tree has room** (`trees.room`), from the outlines of the kept plants, the garage and the front door
  and the width of a young redbud's crown in the test pictures. With room, the planner and the brief get the part of the photo
  where it may stand. Without, neither the style's ideas nor a matched yard suggests a tree. A plan that still has one is asked for once
  more, and after that its sentences about the tree are taken out.
- **A tree the homeowner asked for stays** (their own plant choice, the shade tree, or their note). If it hides a plant it is moved, not
  removed.
- **The upper half of every kept plant is measured** (`hidden` in `compose.fidelity`). In about 40 saved pictures it told a tree in front of a
  plant from low plants at its foot. When a new tree covers only one side the measurement looks like brighter light, so then
  the reviewer, who is now asked about each kept plant by name, has to have seen it too.
- A hidden plant is touched up like a lost one: the tree goes and the plant comes back.
- **The first two v26.7 designs had no new tree**, and one kept the bush in full view. The other plan said "trim the mature shrub neatly",
  and the picture cut it down to two round balls. Kept plants are no longer trimmed: not in the plan, not in the brief.
- **A kept plant weighs as much as the house when the better of two drawings is chosen.** The second drawing had the bush back,
  but the first one was used.
- **The reviewer is told about the path the homeowner asked for.** It failed a good picture for a tan strip on the ground.
- **The path the homeowner asked for can't be taken out.** In the fourth design the reviewer called a good picture's path an added object, and
  the second drawing removed it. A path is never an added object now, the reviewer's words about it aren't passed on, the second drawing is
  told to keep it, and the reviewer has to say where it runs. A picture without it fails.
- The room is judged on the safe side, so more yards get a design without a new tree.

## Consequences

- A design costs about 5 to 9 cents instead of 7 to 15.
- `compose.yard_only` and `paving.restore` are gone, with their tests.
- Small differences in the sky or on a neighbour's house can show, because they are no longer covered up.
- The limits come from a few sample homes. `scripts/run_test_set.py` saves the measurements and the brief for
  each design, so they can be checked again on more photos.
- To go back: set `geminiModel` to `gemini-3.1-flash-image` for the old model, or deploy v25.5 for the old engine.
