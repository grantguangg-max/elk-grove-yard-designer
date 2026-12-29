# 0049: Fixes from the end-to-end site test

**Water ratings.** WUCOLS (Region 2, checked December 28, 2026) rates 'Pacific Mist' and 'Emerald Carpet' manzanita moderate. The City's rebate takes
only very low and low, and neither is on its plant list. The California native style led with one and the sample plan with the other.

- The style's first plant is now 'John Dourley' manzanita: low in WUCOLS and on the City's list (May 2025), about 3 ft by 6 ft, blue-green. The home
  page and the sample yard name it too; the rounded gray-green shrubs in those pictures fit it at least as well as a flat carpet did.
- The sample plan's driveway border is 'Bee's Bliss' sage (low, a 1 ft carpet), and its other ratings follow our list. All City checks still pass.
- "Very low water" for the style is now "Low water". Pacific Mist stays in the plant list, marked moderate.
- The other three styles still suggest some moderate plants. Their designs already say so in the rebate line. Not changed.

No design has been drawn with the new plant yet.

**Landscapers.** None have joined (`partners.json` is empty), so the quote form, the choice under the estimate, the whole-home plan, the home page, the
confirmation email and the help chat now say we're still signing them up. The form and the email switch back by themselves once one is
added; the home page and `chat_knowledge.md` don't, and a test fails then as a reminder.

**Help chat.** Bold and list marks in an answer are shown as bold and bullets instead of asterisks. The text is still added as text, never as HTML.

**Parkway strip.** No fire pit, patio or vegetable beds are offered for the strip by the street.
