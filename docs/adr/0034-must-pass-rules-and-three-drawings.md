# ADR-0034: Must-pass rules before points, and at most three drawings

Date: December 27, 2026
Status: Proposed

## Context

Every picture was already reviewed, drawn once more when it failed, and the better of the two was shown. But "better" was one sum of
points. Losing a kept bush cost as much as a plant on a walk, so a prettier picture could win without the bush. Grant asked for a score
with a threshold, corrected instructions, a maximum number of tries, and the best picture at the end.

## Decision

- **Must-pass rules come first** (`worker.MUST`): the same scene, the house, the garage, the kept plants, nothing invented behind
  removed plants, and the lawn and the path that were asked for. A picture that breaks one never passes, and never wins from one that doesn't.
- **Points for the rest** (`worker.POINTS`), 0 to 100. A picture needs 92. Each check is worth at least 11, so one failed check is
  still a fail, as before. The points mostly choose between pictures that didn't pass.
- **At most three drawings.** The first good one ends it. The second is a touch-up or a new start, as before. The third always starts
  over from the photo and names every problem seen so far, because editing an edited picture adds new mistakes.
- **When all fail**, the one with the lightest broken rules is shown, with the existing note about what is off.
- **Changing plants in a finished design** still takes at most two.
- **A second, open question** (`worker.look`) says which new paths there are and how each kept plant looks, without being told what was
  asked for. Asked about "the path that was asked for", the reviewer described it from the request in a picture that had none.
  A plant counts as altered when that answer and the measurement of its lower half (`part_changed`) agree: the answer alone was wrong
  about an intact bush in 4 of 12 pictures. An altered plant weighs a little less than one that is gone or hidden.
- **A close look before a plant counts as altered** (`worker.still_there`). On other houses the two together still flagged bushes with new
  flowers at their foot. So a flagged plant is cropped out of both pictures and asked about once more.
- **A lawn is missing only when it isn't seen either.** One in a tree's shade measured zero. "Pathway" is no longer an added object.
- **Side yards keep the walk they have.** Two real side yards scored 97 with part of their concrete gone. The brief said to keep the walk
  and also to make a stepping-stone path. Now a side yard whose walk is outlined gets no second path (`side_walk`), and what covers that
  walk is measured (`walk_lost`).
- **Raised beds, sheds, gates and equipment** are named in the plan's keep list, and the open question lists the ones that are gone.
- **No bed on paving.** The planner was told that a zone may be "the bed along the house", and put one on the concrete in both side yards.
  With a walk that runs through, only the outlined unpaved ground may be planted, and a zone or sentence along the house is taken out
  (`off_the_paving`), and so is a second path. The planner is asked once more first. In back yards the patio and walks are measured too, unless a new patio or path was asked for.
- **The photo check names the built things** that stay, and the open question asks about each one by name. Asked in general, it never
  noticed two raised beds that were gone.
- **Narrow side yards** are accepted from 10% yard in the photo instead of 25%, and a very small one gets the smallest size, 50 sq ft,
  instead of the form's usual 600, which priced it far too high.
- **`scripts/score_saved.py`** scores saved drawings again without drawing, to compare the checks with a verdict by eye.

## Consequences

- A third drawing adds about 4 cents, only after two failures.
- The worker's time limit goes from 4 to 5 minutes and the queue's from 8 to 10. No drawing starts later than 2 minutes after the first
  one began, so the limit isn't reached. The page waits 6 minutes.
- The daily limits count designs, not drawings, and stay as they are.
- The open question adds about half a cent and a few seconds for each drawing.
- The score is only as good as the checker. On 12 saved stucco drawings judged by eye, each scored twice, the first version of
  these rules failed no good drawing and caught 4 of 6 bad ones. It missed the path that was gone and a bush whose lower half was replaced,
  which is why the open question was added.
- Nearly every review gives the same style mark, so the points rarely separate two drawings. The must-pass rules do most of the work.
