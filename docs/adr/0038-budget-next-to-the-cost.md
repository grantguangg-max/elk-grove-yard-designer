# ADR-0038: Every budget choice changes something

Status: draft. Changes ADR-0027, where the demo asked for a budget together with the style.

- The sample yard has one picture per style, made in advance. Asking for a budget before "Show the design" suggested that the
  picture would follow it, and it can't. The budget now sits next to the cost as "Compare with your budget", with a line that
  says the picture stays the same. "Not sure yet" is gone there, because it did nothing.
- When the sample is over the budget, the demo shows the ballpark of the lighter version that "Redesign this to fit my budget"
  would make. `scripts/make_demo.py` works it out with `estimate.fit_budget`, so it matches the site.
- On a real design, the budget goes to the planner and to the plan's phases. The ballpark comes from the size, style and
  choices, so the budget alone doesn't move it.
- The result page offered "Redesign this to fit my budget" when only the high end was over. The server has nothing lighter to
  make then and answered "This design already fits your budget." The button now shows only when the low end is over, too.
