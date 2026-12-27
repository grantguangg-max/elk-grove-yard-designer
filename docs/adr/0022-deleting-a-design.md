# ADR-0022: Homeowners delete designs

Date: December 22, 2026
Status: Accepted

## Context

Every version a homeowner made stayed in their list and in My home until it
expired (90 days; 7 for trial designs). With views and "Try another version",
lists filled up with versions people didn't like, and there was no way to remove
a design short of emailing us.

## Decision

`DELETE /api/designs/{id}`, from a "Delete" link on the design's page, confirmed
inline ("Delete this design? … Delete design / Keep it"), with no browser pop-up.

- **Hard delete, right away:** the design record (a conditional delete: only a
  finished, failed or rejected design with no quote request), its two images in
  `designs/`, its share record (the public link answers "gone"), and its id in
  the account's list (removed by index with a condition on the value, retried once
  if the list moved).
- **Kept:** the photo and any marked-area masks in `clean/`, because other versions
  of the same photo use them; they expire on their own after 30 days.
- **My home:** one version fewer. If it was the view's pick, the newest other
  finished version of that view becomes the pick (with its photo fingerprint); a
  view added later with no versions left is removed; an area with none left at all
  is removed. The page then shows the new pick ("This is now your pick"), the
  view's existing pick, or the new-design page, with a one-time note.
- **Not deletable from the page:** a design still being made (the worker would
  write to it), and a design sent to landscapers in a quote request, single or
  whole-home: they have it, and the request is our referral record. The privacy
  policy says to email us for those.
- **Not refunded:** deleting doesn't give back the day's design; the image was
  already paid for.
- Counted as `design_deleted` in the admin funnel.

## Options considered

| Option | Pros | Cons |
|---|---|---|
| A. Hard delete now (chosen) | What people expect "delete" to mean; nothing to clean up later | No undo |
| B. Soft delete (hidden, purged later) | Undo possible | Images stay; every read path must skip deleted designs; the privacy policy would have to explain a grace period |
| C. Delete quoted designs too, keeping a separate quote record | Fewer refusals | A second record type and admin view for a rare case |

## Consequences

- The API function can now delete objects under `designs/` (IAM, one statement).
- Designs that matched a deleted design keep working: the worker already goes ahead
  unmatched when the source design is gone.
- Follow-up emails for a deleted design stop (the mailer already stops when the
  design is missing).
