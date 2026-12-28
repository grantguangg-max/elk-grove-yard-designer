# ADR-0039: The "your design is ready" email goes only to people who left

Status: draft. Changes the ready email of ADR-0017. The emails stay off: `/yardviz/design-emails` isn't touched.

- ADR-0017 sent one email for every finished design, right away: up to 3 a day, and 10 with a Pass, even with the design on
  screen. Grant doesn't want to spam homeowners.
- Now the worker puts a message on the design queue when a design finishes, delayed by 10 minutes. Then it sends the email
  only if the owner hasn't opened that design and had no ready email in the last 24 hours, Pass buyers included.
- "Opened" means the design page got the finished design while the page was in view (`?seen=1`). A tab left open in the
  background doesn't count until the visitor comes back to it.
- Of several designs finished while someone is away, only the first gets an email. It links to that one.
- The day 2 and day 6 emails still start with the first finished design, whether or not a ready email goes out.
- The email no longer tells Pass buyers that they get 3 free designs a day.
- The delayed message uses the design queue, so nothing new runs or costs more. For up to 10 minutes after a design, that
  queue shows one delayed message. Only the worker may now also write to it.
- If sending fails, the email is dropped, not retried, so nobody gets it twice.
