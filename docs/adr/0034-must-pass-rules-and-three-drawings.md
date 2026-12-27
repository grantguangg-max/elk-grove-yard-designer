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
- **`scripts/score_saved.py`** scores saved drawings again without drawing, to compare the checks with a verdict by eye.

## Consequences

- A third drawing adds about 4 cents, only after two failures.
- The worker's time limit goes from 4 to 5 minutes and the queue's from 8 to 10. No drawing starts later than 2 minutes after the first
  one began, so the limit isn't reached. The page waits 6 minutes.
- The daily limits count designs, not drawings, and stay as they are.
- The score is only as good as the checker.
