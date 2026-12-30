# 0069: When Google refuses a drawing

On December 30, 2026 a homeowner's design failed with "Our design service is busy". Google had answered "HTTP 429" twice, very likely because our monthly
spending cap was reached. We could not be sure: the code dropped Google's explanation. Nobody was told, because a 429 counted as a hiccup. The one retry came
after 10 minutes, while the page stops checking after 6.

## Decision

- Google's own message is kept (300 characters) in the log line for every refusal.
- A 429 whose message names a spending cap or limit fails the design at once. Waiting can't fix it. The page says "Our design service is having trouble right now".
- Any other temporary refusal is still retried once, now after 45 seconds instead of 10 minutes (`RETRY_SECONDS`).
- If the retry is refused too, the worker writes the `gemini_error` line that the existing alarm watches, so Grant gets an email. A busy Claude doesn't send it.

## Limits

- The spending cap is recognized by Google's wording. If that changes, the design is retried once and the email still comes, only later.
- The alarm email says that Gemini is failing, not why. The reason is in the worker's log.
- A refusal of a second or third drawing sends no email: the homeowner still gets the first one.
- One alarm covers a run of failures: no second email until it has gone back to OK.
- Still one retry. More would hold the page longer and cost more when Google does draw.
