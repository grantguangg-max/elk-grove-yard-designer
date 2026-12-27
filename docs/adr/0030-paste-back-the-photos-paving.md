# ADR-0030: Paste the photo's own paving back into automatic front-yard designs

Date: December 23, 2026
Status: Replaced in v26 by [ADR-0032](0032-show-the-picture-as-drawn.md); the paving is still found, now to measure it. Was: Accepted

## Context

After ADR-0029's brief changes, all five designs of the sample home still narrowed the
public sidewalk, and most covered the short walk from the driveway to the door. One
removed the sidewalk entirely. The stricter review caught the walk in four of the five,
but the one retry never fixed it. Gemini redraws the whole photo, and wording can't
hold the pixels at the bottom of it.

The marked-area route has never had this problem. It pastes the original photo back
outside the area the homeowner shaded.

## Decision

For automatic front-yard designs (no marked area, not a plant edit), `paving.restore`
runs after alignment and before the review:

1. **Find the original photo's paving.** The work happens at a quarter of the photo's
   size, in Pillow only.
   - **Sure paving:** near-gray (HSV saturation under 26) and smooth. Smooth means the
     median local contrast in each 4x4 cell is under 20. It must sit in the bottom 45%
     of the photo, and be a piece that touches the bottom 8% (the street) or covers at
     least 0.6% of the photo (a sidewalk band).
   - **Growing:** from there, the mask grows through likely paving: saturation under 38
     and contrast under 45. It may jump up to 7 columns sideways (a tree trunk across a
     walk) or 2 rows up or down (the line between a curb and the street).
   - **Ceiling:** the mask stops 6 rows above the top of the sure paving, so walls and
     the garage door are left out.
2. **Paste back only what changed.** Where the design differs from the original (any
   channel off by more than 42, after a light blur), inside that paving, the original
   is pasted back with a 3 px feathered edge.
3. **Skip when it looks wrong.** If nothing changed, the design is untouched. If more
   than 25% of the photo would be pasted back, the design is left as it is.

The share pasted back is logged (`paving_restored`) and stored in the design's
quality notes.

The method was tuned in the browser on the sample home's photo and its six designs,
and the Python version gives the same mask on that photo (33.3% of the photo, the same
walk and ceiling). One test used a design's dry creek and boulders as if they were the
original photo: no rock or boulder was pasted back.

## Consequences

- The sidewalk, curb, street, driveway and walks in automatic front-yard designs are
  the photo's own. Plants that spill over them are cut at their edge, which the rules
  already forbid.
- The review sees the restored image, so fewer designs need the second render.
- **Not covered:**
  - A walk hidden behind something wider than 7 columns.
  - Paving that isn't near-gray, such as red pavers or tan stamped concrete.
  - Back and side yards, where a patio may be meant to change.
- **Known risk:** a smooth gray object that touches the paving, such as a large flat
  boulder right at the sidewalk, could be pasted back over the design's planting there.
- About half a second per render.

## Revision (v24.6, December 23, 2026)

The first real runs showed two gaps.

- **Mid-century ranch: nothing was found to paste back.** Real phone photos show
  concrete grain, and the photo is stored as a JPEG, whose compression blocks raise
  the texture measure. Only the street qualified as sure paving. The ceiling then
  sat just above the street, so the sidewalk and driveway were never reached.
- **Craftsman: the sidewalk under the street tree was missed.** Concrete in dappled
  shade is dark and bluish, which made its saturation look high. Gemini narrowed
  that sidewalk to about half its width, and only 0.27% of the photo was pasted back.

Changes:
- **Thresholds:** saturation 34 for sure paving and 40 for growing; texture 30 and
  55. Gravel, river rock and boulders measure 60–100.
- **Shade rule:** a pixel counts as paving if it is at least moderately bright, has
  a small color spread, leans blue (b − r ≥ 8) and isn't green.
- **What stays out:**
  - Yellow pixels (min(r, g) − b ≥ 30): dry lawn, sand, bark.
  - Warm dark pixels (brightness under 100 with b < r): lawn, mulch and trunks in
    shade.
- **Seed pieces:**
  - A piece of sure paving that spans 35% of the photo's width counts on its own.
  - Pieces cut apart by cracks, joints or JPEG blocks join the main pieces when
    they're within a jump of them. This happens before the ceiling is set.
  - Growing may jump 3 rows up or down instead of 2.

Checked on JPEG copies of all six sample photos: the sidewalk, driveway, walks, curb
and street are found in each. Walls, garage doors, brick piers, lawn (sunny, dry or
shaded) and trunks are left out.

Using a design's dry creek as if it were the original photo, no rock or boulder is
pasted back. On the Craftsman design, the full-width sidewalk comes back (3% of the
photo).

## Revision (v24.7, December 23, 2026)

The first Craftsman design after v24.6 came out as a collage:
- two curbs,
- a broken curb with flagstone running into the street,
- half-transparent lavender on the driveway,
- a hard-edged band of different sky at the top.

Gemini had drawn that picture 62 px lower and 3% smaller. Alignment fitted the house,
but Gemini's sidewalk, strip and curb were in different places from the photo's.
Pasting the old paving over them pasted 15% of the photo and mixed the two.

- **Skip when the change is too large.** Paste-back now runs only when what changed is
  paving-sized: at most 8% of the photo, and at most 35% of the photo's paving.
  Otherwise the design stays as Gemini drew it, and `paving_skipped` is logged.
  - Earlier good restores: 2.5–4.3% of the photo, 8–25% of the paving.
  - This one: 15% of the photo, more than 80% of the paving.
- **Fade the alignment border.** When alignment shifts the design, the photo fills the
  uncovered edge. That join now fades over about 24 px instead of a hard line (align.py).
- **Softer paste edge:** the pasted edge's feather drops from 3 px to 2 px, so less of a
  plant shows half-transparent at the edge.
