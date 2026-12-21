# ADR-0015: Help chat answered by Claude from a fixed fact sheet

Date: 2026-12-21
Status: Accepted

## Context

Visitors ask the same questions (free limits, the Project Pass, refunds, the lawn
rebate, privacy), and homeowners who bought a Pass sometimes need to know its
status. Grant has 3 to 5 hours a week, so answering every question by email
doesn't scale, but a wrong answer about money or the rebate is costly.

## Decision

- **Answers only from a fact sheet.** `services/app/chat_knowledge.md` holds the
  facts the site already states (pricing, terms, privacy, the rebate page). The
  system prompt tells Claude Haiku 4.5 (Bedrock, the model the photo check
  already uses) to answer only from it, and to say "not sure" otherwise.
- **Reads, never writes.** For a signed-in homeowner (session cookie), the API
  adds their own account facts: Pass status, designs today, the last 5 designs.
  The model has no tools, so it cannot grant passes, refund, delete or email.
  Refunds and anything else go to Grant.
- **Handoff to a person.** When the visitor asks for a person, a refund or
  reports a problem, the model ends with a marker; the page offers "Message
  Grant". That emails grant@yardviz.com with the conversation, reply-to the
  visitor's address (the account email when signed in).
- **Conversation kept on the server.** `CHATLOG#<id>` holds the turns, so a
  visitor can't fake earlier assistant answers; only the new question comes
  from the browser. Kept 90 days (DynamoDB TTL), long enough to follow up on
  support and refund questions, and readable in the admin
  portal's Chats tab. Logs record counts, never the text.
- **Cost and abuse limits.** 800 characters a question, 25 questions a
  conversation, a site-wide daily cap (`chatDailyTotal`, 400) and a per-address
  cap (`chatPerIp`, 60), plus the API's existing throttle. A model error
  returns a polite fallback with the handoff.

## Alternatives considered

- *A hosted chat widget (Intercom, Tidio and similar):* quick, but a third-party
  tracker on every page and a monthly fee, against the privacy promise and the
  budget. Rejected.
- *Retrieval over the whole site (a knowledge base with embeddings):* more
  infrastructure than a one-page fact sheet needs today.
- *Letting the model act through tools (resend links, start refunds):* useful
  later, but each tool needs its own checks. Deferred.

## Consequences

- The fact sheet must be updated when prices, terms or the rebate change; the
  chat is only as current as that file.
- Each question costs one Haiku call with a few thousand tokens of prompt,
  capped by the daily limit.
- The SES sandbox doesn't block handoffs: they go to grant@yardviz.com, a
  verified address.
