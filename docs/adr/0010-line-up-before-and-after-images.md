# ADR-0010: Line up the before and after images, pixel for pixel

- **Status:** Accepted
- **Date:** 2026-12-15
- **Decider:** Grant Guan

## Context

- On the first real designs, the before/after slider "jumped" while dragging: the house in the concept sat a little higher, lower or larger than in the photo.
- Two causes:
  - **Different images.** Gemini returns its own size and shape (for example 1376x768 for a 1536x1152 photo) and can shift or zoom the scene slightly as it redraws it. The page then stretched and cropped the photo to fit the concept's box, so the two were cropped differently.
  - **The slider itself.** It resized a container on every move (so the browser re-laid out the page), and relied on an invisible built-in range handle, so a click anywhere snapped the line.
- Gemini's `aspectRatio` setting is reported as unreliable for edits on this model (Google AI developer forum, March and May 2026), so we can't rely on asking for the right size.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Worker fits and aligns every result with Pillow, saves a matching "before" | Exact same size every time; fixes small drift; old designs still work | Adds a Lambda layer (about 20 MB) and about 1 s per render |
| B. Only fix it in the browser (stretch the concept to the photo's box) | No backend change | Same size, but Gemini's shift and zoom stay, so it still jumps |
| C. Ask Gemini for the photo's aspect ratio | One line | Unreliable for edits; still no fix for drift |

## Decision

We chose **A**, plus a rebuilt slider.

- **One "before" for everything** (`align.prepare_base`): the cleaned photo, upright, long side at most 1600 px. Claude, Gemini and the page all use this exact image. It is saved as `designs/<id>-before.jpg` next to the design, so it also lasts the full 90 days.
- **Fit, then align** (`align.match_to`): centre-crop Gemini's result to the photo's shape, resize it to exactly the same pixels, then search for the zoom (within ±4%) and shift (within ±5%) that best lines up the edges (roofline, windows, curb). It runs coarse-to-fine on small edge maps and only applies a correction that clearly beats leaving it alone. Any thin border the correction uncovers is filled from the photo. The review checks the aligned image, which is what the homeowner sees.
- **Pillow** comes from a Lambda layer built by `scripts/build_layer.sh`, which downloads Pillow's ready-made ARM64 wheel (no Docker). The worker gets 1024 MB, which on Lambda also means more CPU.
- **Slider** (`web/compare.js`, shared by the home page and results): both images in one box; dragging only moves a `clip-path` edge and the line (no layout); one update per screen refresh; pointer events for mouse, pen and touch (sideways drag moves it, vertical swipe still scrolls); keyboard support; images are decoded before they are shown or swapped. The API returns `image_size` so the box has the right shape before the images arrive.

## Consequences

- **Good:** the house stays still while you drag; designs load faster (JPEG instead of PNG); old designs still display (they fall back to the uploaded photo).
- **Bad / trade-offs:** about 1 s of extra compute per render; one more build step before `cdk deploy`; a correction can't fix it if Gemini moves the camera a lot (then nothing is applied, and the quality review should flag it).
- **Measured** on test images: drift of up to 3% zoom and 30 px shift was recovered to within about 1 px at the roofline; 71 automated tests pass, including the new alignment tests.
