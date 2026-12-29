# 0056: Plant facts from our list, and what a guest sees when the free design is used up

A second test of the whole site (December 29, 2026) found three things that matter and some small ones.

- **Plant facts.** A design called Santa Barbara daisy yellow and a California native. It is white to pink and from Mexico, and our own list said so. Now
  `plant_facts.py` holds each plant's reason against `plants.psv`: flower color, bloom season, evergreen, California native, toxic to pets, low water. A
  reason that contradicts the list is replaced by what the list says. This happens when a design is shown, so older designs are corrected too. The planner
  also gets the flower colors of its style's plants, and a wrong color beside a plant's name is taken out before the drawing. No extra model call.
  What the list can't settle stays as written, and so does a plant that isn't on it. Which plants are native is a new list in that file.
- **The used-up trial.** Below every choice, the button was dead and said "no email needed". A guest now gets one button that saves the design with an
  email. The photo and the choices are kept in the browser for 24 hours and come back after the sign-in link, on the same device.
- **Keep and replace.** A tree could be ticked under "Keep these as they are?" and be replaced, and the drawing was told both. The form now unticks it,
  says so, and ticks it again when the plant stays after all. The server applies the same rule (`area.kept_names`, `web/keep.js`), and "every tree stays"
  no longer goes to the drawing when a tree is to be removed. When a name could mean several plants and only some go, the form asks.
- Small ones: no counting animation on prices; a picture, the time and the cost in "Your recent designs", with designs made since the page loaded; notes on
  the photo end between words; "your photo looks great" only without advice; the rebate worksheet adds up; negative numbers in the rebate calculator; the
  waitlist wording on the home page; a line that the design is saved first.

Not done: a free sample of quantities and pot sizes. That gives away part of the Project Pass, so Grant decides. Walls and fountains are ADR-0055.
