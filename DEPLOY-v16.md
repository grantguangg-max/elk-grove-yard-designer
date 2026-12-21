# YardViz v16: first design without an email, sample yard, design emails

This package also contains everything from v15.1, so deploy it even if v15.1 didn't go out.

## What changed
1. **Design before email.** Visitors choose a photo and get 1 free trial design a day without an email.
   Guests share a pool of 10 designs a day (of the site's 20); at most 2 per network a day.
2. **Save this design.** On a trial design, visitors enter their email. The link saves it to their account
   (kept 90 days), signs them in and gives 2 more designs that day. Unsaved trial designs are deleted after 7 days.
   Sharing, quotes and the Pass need a saved account.
3. **Sample yard.** "Try the sample yard" on the home page and the design page. For now it uses the home page
   example photo; your own photo replaces it later (samples/README.md).
4. **Design emails, off for now.** A "design ready" email, and day 2 / day 6 tips for people who ticked
   "Send me updates". Each email has an unsubscribe link. They turn on with two SSM settings once SES production
   access is approved and you have the PO box.
5. Home page start card: "Design my yard free" and "Try the sample yard" buttons instead of the email form.
   "Sign in" links go to the sign-in view.
6. Privacy policy (effective December 22, 2026) and terms describe trial designs, the 7-day lifetime, hashed-IP
   counters and design emails. The help chat knows the new flow.
7. Admin funnel starts with "Tried it without an email" and "Made a trial design".

## Deploy
From your repo root:

    unzip -o ~/Downloads/yardviz-guests-v16.zip
    grep -c guest_started services/app/api.py
    python3 -m pytest -q
    cd infra && cdk deploy YardSiteStack

The grep should print 2 or more. Expect 135 tests passing. CloudFormation adds: the MailerFn Lambda and its
hourly schedule, two SSM parameters (/yardviz/design-emails = off, /yardviz/mailing-address = none), the
sample-yard copy into the media bucket, and two API routes (POST /api/sample, GET /api/unsubscribe).

## Check after deploy
Use a private (incognito) window so no sign-in cookie is present.
- yardviz.com: the start card shows two buttons. "Try the sample yard" opens the design page with the sample photo
  checked and the choices form open.
- Make the trial design. The result shows "Save this design"; Share and Get quotes are hidden.
- Back on "New design", it says "That's today's free trial design. Save it with your email to get 2 more today."
- Save it with your own email (SES sandbox: verified addresses only). The link lands on the saved design,
  signed in, with 2 designs left today.
- yardviz.com/plan.html#sample shows the sample plan (from v15.1).

## Turning on design emails (later)
After SES production access is approved:

    aws ssm put-parameter --name /yardviz/design-emails --value ready --overwrite

Follow-ups also need your postal address. When the PO box is set up, send me the address and I'll give you
the exact command, then switch the mode to "all".

## Commit
    git add -A && git commit -m "v16: trial designs without email, save to account, sample yard, design emails (off)"
    git tag v0.4-guests && git push && git push --tags
