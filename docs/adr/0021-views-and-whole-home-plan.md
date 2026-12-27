# ADR-0021: Views of one area, and the whole-home plan

Date: December 22, 2026
Status: Accepted

## Context

v20 made "My home": areas (front, back, side yards, strip, named areas), one pick
each, and matching between connected areas. Two gaps were left:

- **Wide areas.** A wide front yard doesn't fit one photo. Homeowners take one
  photo left of the driveway and one right of it. In v20 the second photo was just
  another version of "Front yard" and replaced the first as a candidate pick, so
  the two halves could never be designed together.
- **Putting it together.** The picks were meant to feed a whole-home plan (Project
  Pass). Each design already has a cost, a shopping list and rebate figures, but a
  homeowner with three areas had three separate plans, three shopping lists, and
  three rebate estimates that each assumed the $5,000 cap for themselves.

Named areas also connected to nothing, so a "Patio" off the back yard couldn't
match it.

We checked how others handle several photos of one space. Human design services
ask for several angles per space (Yardzen asks for six angles of a yard; Havenly
asks for a doorway shot and each corner, because corners show how the space
connects). AI yard tools we looked at (Arden, iScape) design one photo at a time
and don't link photos of the same yard. So views are a differentiator, but not a
proven pattern in AI tools; we count how often they're used.

## Decision

**Area → View → Version.** An area can have up to 4 views. Each view has its own
versions and its own pick.

- **Storage with no migration.** The first view (`v1`) keeps the area-level fields
  it always had (`pick`, `versions`, plus a new optional `view_label` and `look`);
  views added later live under `areas.<id>.views.<v2..v4>`. Homes made in v20 are
  already valid v21 homes, and code that read `area.pick` still works, because
  `homes.public()` also gives each area a `pick`: its first view with one.
  (`views` is a reserved word in DynamoDB expressions, so updates use `#w`.)
- **Designs** keep `view_id`. Variants and plant changes stay in their view. A
  request without a view (a page cached from v20, or an unknown id) goes to the
  first view, so old clients keep working.
- **Which view?** When a photo is for an area that already has designs, the form
  asks which view it shows, or "A new view" with a name (required; the first view
  can be named at the same time). The same name twice reuses that view. Changing an
  existing design keeps its view without asking.
- **Photo fingerprint (no AI call).** At the photo check the API computes a 64-bit
  difference hash of the photo (`photo_check.look`: shrink to 9×8 grey pixels, one
  bit per left/right brightness comparison). Designs copy it; a pick stores its
  design's fingerprint on the view. A new photo whose fingerprint is within 12 of 64
  bits of a picked view's is pre-selected as that view, tagged "From your photo".
  Otherwise "A new view" is pre-selected. It only pre-selects; the homeowner
  confirms. Tests check that a shifted, brighter photo of the same scene stays
  under the threshold and a different scene doesn't.
- **Matching within an area.** A view matches another view of the same area that
  has a pick, before any connected area. The planner is told it's another view of
  the same garden from a different spot; Gemini gets the other view's pick as a
  reference ("where the two photos overlap, show the same beds and path; don't copy
  its layout or camera angle"). Same switch as v20; on by default.
- **Named areas choose a connection:** front yard, back yard or neither
  (`areas.<id>.connects`). The front and back then also list the named areas that
  chose them, and matching follows those links both ways.

**Whole-home plan (Project Pass), `GET /api/home/plan`, page `home-plan.html`.**

- Built in code from what each picked design already has: cost by view, area and
  home; a per-area plant table by view; one shopping list where the same plant in
  the same pot size is added up across areas; materials added up by item and unit.
- **Rebate:** total grass replaced across all picks × $2.50, with the $5,000 cap
  counted once for the property (each design's own plan assumes the whole cap).
  Plant coverage is checked per area, because the City judges each converted area
  on its own.
- **Shopping lists:** a pick whose own plan was never opened has no list yet. The
  plan makes up to 4 missing lists per request, in parallel threads (only the
  Bedrock calls run in threads; saving stays on the request thread because boto3
  resources aren't thread-safe), waiting at most 18 s to stay inside the API's 28 s
  limit. Anything still missing is returned as `pending`; the page asks again
  every 4 s. A list that fails stays pending instead of failing the plan.
- **One quote request** (`POST /api/home/quote`, Pass): the same form and consent
  as a single-design request, sent once to each landscaper with the photo and pick
  of each view (up to 6 views, 12 images). At most once every 30 days per home
  (conditional write on `HOME#.quote_at`).
- **Overlap warning:** each view is sized from its own photo, so overlapping photos
  can count a strip twice. The plan says so beside every multi-view area's cost.

**Counts** under the admin funnel: `view_added`, `home_plan`, `home_quote`.

## Options considered

| Option | Pros | Cons |
|---|---|---|
| A. Views inside an area (chosen) | One garden per area; picks per view; old homes valid as-is | One more question when a photo is for an area that already has designs |
| B. Make each photo its own named area ("Front yard left") | No new concept | Matching and the plan treat them as different gardens; the rebate and cost roll-ups are by area, so they'd be wrong |
| C. Stitch photos into a panorama first | One image per area | Panoramas distort; Gemini edits them poorly; more photo work for homeowners |
| D. Ask the AI whether two photos show the same spot | Smarter guess | A vision call (~$0.003) on every photo for a pre-selection the homeowner confirms anyway; a hash is free and instant |

## Consequences

- **Cost:** each view is a normal design (about $0.08, up to $0.17 with a retry) and
  uses one of the day's designs, so the daily caps are unchanged. Matching adds one
  reference image to the Gemini call. The whole-home plan has no model call of its
  own; only missing shopping lists cost anything (about 1¢ each, made once).
- The fingerprint is 16 hex characters derived from a photo the homeowner uploaded
  to design their yard. It's kept on the photo, the design and the picked view, and
  is used only to pre-select a view; it can't be turned back into the photo.
- Two "new view" requests at the same moment can get the same view id and share
  that view (first name wins). Acceptable at this scale.
- The review doesn't check that two views really look like one garden; the plan
  shows which plants every view repeats so the homeowner can see it.
- Square feet can double-count where photos overlap; we warn rather than guess.

## Interview summary

> A wide yard needed several photos designed as one garden, and the picks needed
> to roll up into one plan. I added views under each area, stored so the old
> records were already valid, with no migration. A 64-bit perceptual hash computed
> at upload, with no AI call, recognizes a photo from a spot that was designed
> before, and every view is matched to the area's other views through the same
> reference-image mechanism as connected areas. The whole-home plan is plain
> arithmetic over data each design already has: costs, a merged shopping list,
> and the lawn rebate with the cap counted once per property, which per-design
> plans got wrong. Missing shopping lists are made in parallel inside the API's
> time limit and the page polls for any that are still pending.

## Addendum (v21.1): what the first live view showed

The first real second view was a photo of the whole front of the house, saved in a
named area, "Front Yard Side". It matched the first view well, but:

- **The path went the wrong way.** Named areas got the back-yard path brief ("from
  the back door or patio out into the garden"), so the planner ran the path "from
  side entry toward back yard" and planted sage in front of the door. Now a named
  area follows what the photo check saw (`prefs.photo_area`: front, back or side):
  a named area showing the front of the house gets the entry-walk brief, and the
  planner is told what the photo shows. Front, back and side yards still follow the
  homeowner's own choice, because they told us explicitly.
- **AI water ratings were counted for the rebate.** A plant not on our checked list
  kept the planner's "low", and the rebate pack counted it, though ADR-0019 says AI
  water ratings are never trusted for the rebate. Now each plan plant records
  `water_checked`: true for a WUCOLS rating (our list, or a typed plant an admin
  approved with one). An unchecked plant is still shown with the planner's word but
  isn't counted, and the rule check says to look it up in WUCOLS. Designs made
  before v21.1 don't record it and count as before.
- **Views couldn't be renamed.** An unnamed first view showed as "First view".
  `POST /api/home/view` names or renames a view (2-40 characters, unique within the
  area); the result page shows "Name this view" or "Rename this view" once an area
  has two views.
