# ADR-0009: Use Gemini 3.1 Flash Image for the redesign, driven by a designer's brief

- **Status:** Accepted
- **Date:** 2026-12-14
- **Decider:** Grant Guan
- **Supersedes:** the image-generation part of ADR-0006

## Context

- First real tests (December 14) showed the Bedrock Stability models are the quality bottleneck:
  - Control Structure redraws the whole photo, so the house, garage door and roofline changed. The second-look review caught it every time.
  - Search and Replace keeps the house but only paints from a short phrase; it can't follow a designer's plan.
- Bedrock's image catalog (December 2026) is the Stability suite plus legacy Amazon models; none are instruction-following editors.
- Instruction-based editors are now far ahead on blind-preference editing rankings (December 2026: Gemini 3.1 Flash Image first, GPT Image 2 second) and are what consumer yard-design apps use.
- Cost per edit: Gemini 3.1 Flash Image about $0.045; Stability Search and Replace $0.07 on Bedrock; GPT Image 2 roughly $0.06-0.12 depending on size and quality.

## Options considered

| Option | Pros | Cons | Est. cost per design |
| --- | --- | --- | --- |
| A. Gemini 3.1 Flash Image via Google's API, following a brief Claude writes | Best-ranked editor; keeps the house; follows zone-by-zone instructions; cheapest | Second vendor and API key; photo leaves AWS; not covered by AWS credits | ~$0.06 (~$0.10 with retry) |
| B. GPT Image 2 via OpenAI | Excellent instruction following | Costs more; same second-vendor trade-offs | ~$0.08-0.14 |
| C. Stay on Bedrock: user-painted mask + Stability Inpaint per zone | All AWS and credits | More homeowner effort; quality ceiling of older models | ~$0.25-0.40 |

## Decision

We chose **A**.

- **Claude (Bedrock) is the designer; Gemini is the renderer.** Claude's plan now includes zones tied to landmarks in the photo ("strip between the driveway and the front walk") with specific plants, quantities, sizes and materials, plus a list of things that must not change. Code turns that into one edit instruction: keep list first, then zone-by-zone changes, then realism rules.
- **Second look stays.** If Claude's review fails, Gemini gets one retry with a firmer instruction that names the problem.
- **No Stability fallback (removed December 14 after side-by-side tests).** Stability's Search and Replace still altered the curb and chose wrong plants, and every call cost $0.07, so it was removed from the pipeline, the scripts and the IAM policy. Instead: rate limits use the SQS retry; safety blocks become a friendly "try another photo"; any other Gemini error (bad key, billing, API change) fails the design with a friendly message and logs `gemini_error`, which a CloudWatch metric filter turns into an alarm email.
- **Secrets:** the API key is an SSM Parameter Store SecureString created once with the CLI (never in code, git, or CloudFormation). Only the worker role can read that one parameter, and `kms:Decrypt` is allowed only via SSM. The key is cached for 15 minutes, so rotation needs no deploy.
- **Privacy:** only the cleaned photo (no metadata, no name or email) goes to Google, through the paid API tier. The privacy policy names Google as a processor.

## Consequences

- **Good:** realistic redesigns that keep the house; the image now matches the written plan, plant list and estimate; lower cost per design.
- **Bad / trade-offs:** a second vendor bill; photos leave AWS; if Gemini is down, designs fail until it's back (the alarm tells me).
- **Follow-ups:** numbered plant callouts and a "refine" box (sequential edits); revisit `gemini-nano-banana-2.1` and the newer Interactions API once they're documented for this use.

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [x] Reliability
- [x] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

Bedrock adds an instruction-following image editor (bring the image step back in-house), Gemini pricing changes, or Gemini errors become frequent enough to need a second provider.

## Interview summary (30 seconds)

> Real tests showed the Bedrock image models were the weak link: one redrew the house, the other could only paint from a short phrase. I kept Claude on Bedrock as the "designer", which writes a zone-by-zone brief tied to landmarks in the photo, and moved only the rendering step to Gemini 3.1 Flash Image, the top-ranked instruction-following editor, which is also cheaper per image. The API key sits in SSM as a SecureString that only the worker can decrypt, a log-based alarm emails me if Gemini starts failing, and the same Claude review gates every result. I tested a Stability fallback side by side and removed it: worse results at a higher price.
