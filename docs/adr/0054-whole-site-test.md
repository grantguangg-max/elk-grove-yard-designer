# 0054: What held up from a test of the whole site

Another assistant tested the live site signed in and signed out on December 28, 2026. Each finding was checked against the code first.

**Changed**
- Signing out in one tab left the email, Pass and designs on screen in the others. `signout.js` stores the time of the last sign-out, and every page
  that shows an account reloads when that changes. The server had ended the session all along.
- While no landscaper has joined, buttons say "Join the landscaper waitlist" and the comparison table says "Waitlist". The scripts put the usual
  words back when `partners.json` has one; the home page and the help chat still have to be changed by hand (a test fails as the reminder).
- The Pass card says how many designs are left overall and today, when the daily count starts over, and that nothing renews. Passes from before
  the 60-design limit have no overall count, so they show only today's.
- The sample plan's two phases add up to its total. A plan whose rounded lines don't add up to the total says why.
- The sample yard counted its estimate up from $0. It now counts from the last estimate.
- Both quote forms list what is shared, and the privacy policy names the same things.
- The rebate page no longer says that the rebate never covers the whole project: for someone who does the work themselves it can.
- A style picked on the sample yard is named above the photo button.

**Left for a decision:** the $30,000+ sample pictures with built features, one estimate per area in the whole-home total, thumbnails and names for
saved designs, comparing two designs, showing one plant line before the Pass offer, and photo examples.
