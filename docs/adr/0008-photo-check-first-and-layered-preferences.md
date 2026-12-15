# ADR-0008: Check the photo before asking for preferences, and review each design before showing it

- **Status:** Accepted
- **Date:** 2026-12-14
- **Decider:** Grant Guan

## Context

- In the first version, homeowners filled in the whole form before learning, a minute later, that the photo didn't work.
- Richer preferences (budget, uses, things to keep, sun, upkeep) make better designs and much more useful leads for landscapers, but a long form loses people.
- The photo may go to landscapers, so people, house numbers and license plates in it matter.
- Image generation (~$0.08) is the only real per-design cost; everything cheap should run before it.
- AI redesigns sometimes alter the house or miss the style.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Upload first, quick synchronous check (Claude Haiku, ~$0.003, ~4 s) that also pre-fills choices; three layers of preferences; second-look review with one automatic retry | Instant feedback before effort or quota is spent; fewer questions to answer; fewer bad designs reach the homeowner | One extra model call per photo and up to two more per design; the check runs inside the 30-second API limit |
| B. Keep checks in the background worker only | One code path | Bad photos discovered after the form; no pre-fill |
| C. Long single form, no review | Simple | Drop-off; weaker leads; bad images shown as-is |

## Decision

We chose **A**.

- **Photo check:** browser checks (resize, re-encode to drop EXIF, brightness, blur) → server strips metadata → Rekognition moderation (blocks) → Claude looks at the photo once and reports: is it a yard, share of frame that is yard, light, framing, front/back, sun, a square-footage range with its reference, lawn, things worth keeping, and privacy items. **Code, not the model, decides** reject / warn / ok (for example, reject under 25% yard).
- **Privacy:** people, house numbers and license plates produce a warning, not a block. A browser cover-up tool pixelates areas before re-upload, and the uncovered copy is deleted immediately (unless a design already uses it).
- **Size:** the model's range pre-fills the size field, labeled as an estimate for the homeowner to confirm or change; the design records whether the number was confirmed or typed.
- **Preferences in three layers:** required (yard, size, style, budget with "Not sure yet"), quick taps (uses, features, keep, lawn), and a collapsed fine-tune panel (sun, upkeep, colors, avoid, how much change, a note). Choices are remembered for the next design.
- **Where they go:** the planning prompt, the image prompt and control strength ("how much change"), the deterministic estimate (lawn removal, features, budget check with phasing), and the quote email.
- **Second look:** Claude compares before and after (house preserved, kept items present, realistic, style match 1-5). If it fails, the worker adjusts control strength (more structure if the house changed, less if the style is weak) and renders once more, then keeps the better result and tells the homeowner if neither passed.
- **Try another version:** same photo and choices, new seed, counts against the daily quota.

## Consequences

- **Good:** fewer wasted image generations; richer, budget-qualified leads; homeowners see problems in seconds.
- **Bad / trade-offs:** worst-case cost per design rises from ~$0.08 to ~$0.17 (two renders plus three Claude calls); still bounded by the daily caps. The model's size estimate is rough and must never be shown as a measurement.
- **Follow-ups:** measure how often the second look retries; tune thresholds from real photos; add sample pictures to the style cards.

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [x] Reliability
- [ ] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

Retries happen on more than ~30% of designs (tune prompts or strength), or the photo check becomes a bottleneck under load.

## Interview summary (30 seconds)

> I moved validation to the front: the photo is checked in about four seconds, before the homeowner fills in anything or uses a quota. One cheap vision call answers several questions at once (is it a yard, how big, what's worth keeping, is there a plate or house number), and code applies the rules. Those answers pre-fill the form, so asking for more preferences doesn't feel longer. After generation, a second vision call compares before and after and triggers at most one automatic retry with adjusted settings, which keeps quality up while capping the cost at two renders.
