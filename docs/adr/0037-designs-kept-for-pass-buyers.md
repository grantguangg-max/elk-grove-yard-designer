# ADR-0037: Some of the day's designs are kept for Pass buyers

Status: draft. Changes ADR-0012, where Pass buyers shared the site-wide cap with everyone.

- The site stops at 30 designs a day (was 20), and 10 of these are kept for people with an active Pass that has designs left.
  So everyone else together gets 20, as today, and guests 10 of those, as today.
- A buyer could be told to come back tomorrow because free visitors had used up the day. Now that takes 30 designs, with at
  least 10 of them by buyers.
- Cost, estimated at 3.4 cents a drawing plus 2 cents a design: about 8 cents a design, 12 at most (three drawings). A full day
  goes from $1.60 to $2.40 on average, and from $2.40 to $3.60 at most. A month of only full days is about $72, $108 at most.
- The numbers are `dailyDesignsTotal` and `dailyDesignsKeptForPass` in `infra/cdk.json`. Turning the second to 0 brings back
  one shared limit.
