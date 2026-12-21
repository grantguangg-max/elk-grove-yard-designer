# ADR-0013: Share links for finished designs

Date: 2026-12-21
Status: Accepted

## Context

Homeowners show their before/after to friends and neighborhood groups. Each share
is free marketing, but today the only way is a screenshot, with no link back to
YardViz. Designs contain photos of real houses, so sharing must be the owner's
explicit choice, must not reveal more than the owner chose to show, and must not
outlive the privacy policy's retention promise (designs deleted after 90 days).

## Decision

- **Owner opt-in with a recorded confirmation.** `POST /api/designs/{id}/share`
  requires the owner to tick "My photo doesn't show my house number, license
  plates or people's faces, and anyone with the link may see this before and
  after." The text and time are stored on the `SHARE#<id>` item.
- **Unguessable, separate id.** Links are `https://yardviz.com/s/<12 hex>`
  (48 random bits). The private design id never appears on the public page.
- **Expires with the design.** The share item's `expires_at` equals the design's,
  and the page reads the design's own before/after files. No copies are made,
  so S3 lifecycle and DynamoDB TTL delete everything on the existing schedule.
  The handler also checks `expires_at` itself, because TTL deletion can lag.
- **Server-rendered by the API Lambda, cached by CloudFront.** CloudFront sends
  `/s/*` to the HTTP API with a cache policy keyed on the path only (no
  cookies, headers or query strings) and honoring the Lambda's
  `Cache-Control` (5 minutes for pages, 10 for images). Server rendering lets
  each page carry its own preview tags, so Facebook, Nextdoor and iMessage show
  the before/after card.
- **Preview images drawn on request.** `card.jpg` (1200x630, link previews) and
  `pin.jpg` (1000x1500, Pinterest) are composed with Pillow (the worker's
  layer, now also on the API function) and the site font, then cached at the
  edge. Never stored.
- **Not indexed.** Every `/s/*` response sends `X-Robots-Tag: noindex` and the
  page has `<meta name="robots" content="noindex">`. A public, indexable
  gallery is deferred: it needs per-item approval by a person.
- **Owner can stop sharing** (`POST /api/designs/{id}/unshare`). The page
  returns 410 within the cache time. Pages carry a report address.

## Alternatives considered

- *Static HTML and image copies in a public S3 prefix:* zero Lambda per view,
  but copies would outlive the design unless deleted by date, which S3
  lifecycle can't do per object. Rejected.
- *A static `share.html?id=` page filled in by JavaScript:* simpler, but link
  previews read the HTML before any script runs, so every share would show the
  same generic card. Rejected.
- *Presigned S3 URLs on the page:* they expire after an hour and the preview
  crawlers cache them. Rejected; the Lambda streams images instead (about
  250 KB each, well under the 6 MB response limit).

## Consequences

- Page views count against the API's throttle (10 requests/second). Edge caching
  makes this a non-issue at current traffic; revisit if a share goes viral.
- The before photo is the owner's real house. The confirmation box, noindex and
  unguessable links reduce, but don't remove, the risk of oversharing; the
  report address is the backstop.
- Share counts are visible in logs (`share_created`, `share_viewed` on cache
  misses), not page analytics.
