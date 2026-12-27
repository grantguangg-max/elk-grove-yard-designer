# ADR-0018: Mark the area to redesign

Date: December 21, 2026
Status: Accepted

## Context

The image model edits the whole photo. Even with a careful brief and a second-look
review, it sometimes changes what it was told to keep: a design built a planter
across an open garage and added shutters to the house (ADR-0011 addendum). More
words in the brief lower the odds; they can't make it impossible.

## Decision

The homeowner marks the area to redesign, and the original photo is pasted back
over everything else.

- **Marking (design page, step 2).** The photo with a paint layer: Paint and
  Erase, three-step brush size, Undo, and "Mark the lawn and beds for me". The
  mask lives on an offscreen canvas (long side at most 1,024 px), opaque =
  redesign, and is sent as a PNG with the design request. "Change my choices"
  loads the saved area back.
- **The suggestion.** `POST /api/photos/{id}/area` asks Gemini's segmentation
  (`segmentModel` in `cdk.json`) for replantable areas: lawn, beds, groundcover,
  soil, mulch, gravel; never the house, garage, paving, vehicles, fences or the
  neighbours. Polygons come back as `[x, y]` points (0-1000); points that don't fit
  their box are read as box-relative, because models differ. The answer is saved on
  the photo, so asking again is free. Any failure returns no areas and a "paint it
  yourself" message. 10 a day per person, 300 a day in all. The sample yard has
  its suggestion in `samples/sample-yard.json`.
- **Storage.** `clean/masks/<photo>-<hash>.png` (the mask) and `-view.png` (a
  see-through green version for the result page's "Show the areas I marked"),
  30-day lifecycle like cleaned photos. The design records both keys and the
  share of the photo marked; variants reuse them. At least 0.5% must be marked.
- **The worker.** Gemini gets the photo plus a map (the photo with the area shaded
  and outlined) and a line saying to change only the shaded areas. After lining up
  the result, `area.composite()` blends the design in through the mask, grown
  upward by 5% of the photo height (new plants are often taller than the bed they
  stand in) and softened at the edge; everywhere else is the original photo. The
  review still runs. Designs made before this have no mask and work as before.

## Alternatives considered

- *Automatic only (segmentation, no painting):* fewer steps, but a wrong guess
  can't be fixed and the homeowner can't leave a bed alone.
- *Tap corners to draw shapes:* precise on a desktop, fiddly on a phone; kept as a
  possible desktop extra (see the mockups).
- *Inpainting with a mask parameter:* Gemini's image edit takes no mask, so the
  mask is shown as a second image and enforced by compositing.

## Consequences

- The house, garage, driveway, cars and the neighbours are the photo's own pixels
  outside the area, whatever the image model draws.
- A tall new tree in a small marked bed is cut off at the top of the grown area;
  the brief keeps new plants inside the shaded area.
- One more step before the choices. The suggestion makes most people's step one tap.
- The API reads the Gemini key (SSM SecureString) as well as the worker.
- `scripts/try_auto_area.py PHOTO` shows the suggestion for any photo, to check a
  model before switching `segmentModel`.

## Addendum (v18, December 21, 2026): keep or replace plants, and two routes

- **Keep or replace (step 2).** The same Gemini call now also outlines each shrub,
  hedge and tree on the lot (`kind: "plant"`, at most 8; ids `p1`…). They are shown
  numbered on the photo with Keep / Replace; everything starts on Keep. Replacing a
  plant in front of the house shows a note that the wall or window behind it will be
  drawn. No plants found: the step is skipped.
- **Two routes (step 3).** "Let YardViz decide" (`route: "auto"`): no marked area,
  the brief decides, as before v17. "I'll choose the area" (`route: "mark"`, the
  default): the paint tool. First time, a "How to mark the area" panel opens, with
  "Don't show this again" (kept in the browser's localStorage); "How to mark"
  reopens it.
- **Server side.** The design request carries `route` and `replace` (plant ids). The
  API builds the masks from the saved polygons: on the mark route, replaced plants
  are added to the marked area and kept plants are cut out of it; on both routes,
  kept plants become `keep_mask_key`. The design records `replace_labels` and
  `keep_labels`.
- **Worker.** The brief lists kept plants to leave alone and replaced plants to
  remove completely, showing what continues behind them; for those plants only this
  overrides the rule against revealing what plants hide, and the review is told so.
  After the marked-area blend, the photo is pasted back over kept plants, so they
  are exact on both routes. On the auto route the house relies on the brief alone.
