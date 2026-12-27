# ADR-0024: Quick start for the first design

Date: December 22, 2026
Status: Accepted

## Context

A first design took six numbered steps: the photo, Keep or Replace for every
plant we found, choosing how to pick what changes (with a paint tool open by
default), About this yard, Style and budget, and Quick picks. On a phone that
was about 4,000 px of form before "Create my design", and the two choices that
change the picture most (style and budget) were in step 5. Most of the other
answers were already pre-filled from the photo check.

## Decision

After the photo check, go straight to one card, **Your choices**:

1. The part of the home, as a line with the photo thumbnail ("Front yard, from
   your photo · Change"). **Change** shows the area picker. Views, matching and
   side-yard uses still appear when they apply, because they change the result.
2. **Pick a style** and **Budget**.
3. **More choices (optional)**, folded, with a one-line summary of what's in it
   ("About 550 sq ft · replace part of the lawn · keeping what we found · YardViz
   decides what changes"): size, lawn, things to keep, **What should change?**,
   the Pass plant picker and the old fine-tune choices.
4. **Create my design** in a bar that stays at the bottom of the card while
   scrolling, with "Free · about a minute · 2 designs left today".

Defaults: every plant we found is **kept** and **YardViz decides** what changes
(route `auto`). Both are reachable from What should change?:
**Replace some plants** opens the Keep or Replace step and returns to the form;
**Mark the area myself** opens the paint step and returns to the form;
**Let YardViz decide instead** drops the marking. Choices made in the form
survive the round trip. Changing a design that was marked (or had plants
replaced) still goes through those steps first, as before.

The plant outlines (`POST /api/photos/{id}/area`) are still requested for every
photo, now in the background while the homeowner picks a style. The server needs
them to protect kept plants with the keep mask in the `auto` route, so
"Create my design" waits for the request if it is still on its way. No extra
model calls: it is the same one request per photo as before.

The photo step leads with the two buttons; tips are folded; the line about
sharing photos with landscapers stays visible. The help button moves above the
Create bar on phones.

Three browser events measure whether people use the optional parts:
`more_choices_opened` (only when the homeowner opens it), `plants_step_opened`
and `mark_step_opened`.

## Consequences

- The phone form before Create is about 1,500 px for a first-time guest (was
  about 4,000 px) and the Create button is always on screen.
- Fewer people will mark the area by hand, so more designs use the `auto`
  route, which can drift a little at the edges. The quality review and the
  "Try another version" button are the safety net; `mark_step_opened` and the
  quality pass rate in the admin will show if this needs revisiting.
- No back end change beyond the new event names; old links and the edit flow
  keep working.
