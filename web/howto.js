// "Build it yourself" on the printable plan (ADR-0058): material options, steps and tips. Fixed text, no model call.
// Every figure has its source in docs/adr/0058-build-it-yourself.md. Change it there too.
(function () {
  "use strict";
  // What 10 ft of a 4 ft wide path takes (40 sq ft). Loose material in cubic yards: 40 sq ft x inches / 324.
  var PATHS = [
    { name: "Decomposed granite", match: /decomposed granite|\bDG\b/i, look: "Natural, soft underfoot. Rain soaks in.", effort: "Easiest",
      needs: "0.25 cu yd of base rock (2 in) and 0.25 cu yd of decomposed granite (2 in)", know: "Needs edging. Ask for stabilized granite where you walk often, so it tracks less." },
    { name: "Gravel", match: /\bgravel\b/i, look: "Casual, drains well.", effort: "Easiest",
      needs: "0.3 cu yd of crushed stone (2.5 in) and 0.2 cu yd of gravel (1.5 in)", know: "Needs edging and fabric under the gravel. Hard for wheels and strollers." },
    { name: "Stepping stones", match: /stepping|stepper/i, look: "Informal, for a side path.", effort: "Easy, but heavy",
      needs: "4 or 5 stones, each 24 in wide or more and at least 1.5 in thick, 3 to 6 in apart", know: "Not for the main way to the door: the gaps are easy to trip on." },
    { name: "Concrete pavers", match: /pavers?\b/i, look: "Neat and even. Good for the main walk.", effort: "A few weekends",
      needs: "44 sq ft of pavers (10% spare), 0.5 to 0.75 cu yd of base rock (4 to 6 in) and 0.12 cu yd of sand (1 in)", know: "Rent a plate compactor. The base decides whether it stays flat." },
    { name: "Flagstone, set close", match: /flagstone|natural stone/i, look: "Natural stone, irregular joints.", effort: "Hardest",
      needs: "44 sq ft of stone (10% spare), 0.5 to 0.75 cu yd of base rock (4 to 6 in) and 0.12 cu yd of sand (1 in)", know: "Every stone is fitted by hand. Pick a rough surface that isn't slippery when wet." }
  ];
  var EDGES = [
    { name: "Steel", match: /steel/i, good: "Thin, strong line, straight or curved. Lasts long.", know: "Heavy. Bare steel rusts to brown." },
    { name: "Aluminum", match: /alumin/i, good: "Light, bends into curves, doesn't rust.", know: "Softer than steel: mowers and tires can bend it." },
    { name: "Plastic or bender board", match: /plastic|bender/i, good: "Lowest cost, easy to cut and curve.", know: "Can lift or wave when it has too few stakes." },
    { name: "Brick or stone", match: /brick|stone edg|cobble/i, good: "Wide, classic edge a mower wheel can run on.", know: "More digging: it needs its own level base." }
  ];
  var STEPS = [
    ["Wait for the City first, if you want the lawn rebate.", "Don't remove or kill any grass until the City has approved your application and done the pre-inspection."],
    ["Call 811.", "It's free. Call at least two working days before you dig, and mark your digging area in white. Dig by hand near the marks they leave."],
    ["Measure and mark.", "Measure the beds and compare them with this plan. Lay out the edges with a garden hose, then mark them."],
    ["Check where water goes.", "It must run away from the house and must not collect in a bed that has a solid edge all around."],
    ["Remove or cover the lawn.", "To cover it: mow low, water, and dig the edges along the paving 3 in deep and 8 to 12 in wide. Spread 1 to 2 in of compost, then cardboard overlapping by 6 in, then 4 to 6 in of wood chips. A lawn that stays green in winter takes 1 to 3 months to die. Bermuda grass takes 3 to 8 months and can come back for two years. The City gives you 120 days to finish after approval, so with a rebate, digging the grass out can be the safer choice."],
    ["Build the path and set the edging.", "Before the plants go in, so nobody steps on them."],
    ["Put in the drip lines and test them.", "Run them once and look for leaks before you cover them."],
    ["Set the plants out in their pots.", "Use the spacing on your shopping list, measured from center to center. Look at it from the street and from the window, and move pots until you like it."],
    ["Plant.", "Dig each hole at least twice as wide as the pot and about 2 in less deep than its soil, so the plant sits slightly high. Put the same soil back, with nothing added. Water right away."],
    ["Mulch.", "2 to 4 in deep. Keep it 6 in or more away from trunks and stems."]
  ];
  var PATH_STEPS = [
    ["Mark the width.", "3 ft is enough for one person, 4 ft for two side by side."],
    ["Dig.", "For pavers or flagstone, dig as deep as the base, 1 in of sand and the stone together: often 7 to 10 in. For decomposed granite or gravel, about 4 in."],
    ["Plan the slope.", "Let it fall 1/8 to 1/4 in per foot, away from the house."],
    ["Fill and compact the base.", "In layers of no more than 3 to 4 in. Wet it lightly and compact each layer before the next."],
    ["Set the edging.", "Strips are usually about 4 in high, with most of that in the ground. Follow the maker's stake spacing: some ask for a stake every 18 to 24 in. Where people walk across it, set the top level with the path so nobody trips."],
    ["Lay the surface.", "Pavers and flagstone go on 1 in of loose, level sand. Compact decomposed granite damp, in passes."],
    ["Fill the joints and check.", "Sweep joint sand into dry pavers. Then run a hose: water should leave the path, and no stone should rock."]
  ];
  var TIPS = [
    "Plant in fall if you can. Winter rain helps the roots settle.",
    "Low-water plants still need regular water for their first one to two summers.",
    "Under gravel, lay landscape fabric so it doesn't sink into the soil.",
    "Buy the plants last, when the beds are ready. Pots dry out fast in the driveway.",
    "Order bulk mulch, rock and gravel by the cubic yard. Bags cost more for anything but small beds.",
    "Get a licensed contractor for retaining walls, gas or house wiring, large trees, or water that runs toward the house."
  ];

  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function table(heads, rows) {
    var t = el("table", null, "pl-table"), head = el("thead"), tr = el("tr"), body = el("tbody");
    heads.forEach(function (h) { tr.appendChild(el("th", h)); });
    head.appendChild(tr); t.appendChild(head);
    rows.forEach(function (cells) {
      var r = el("tr");
      cells.forEach(function (c) { var td = el("td"); td.appendChild(c instanceof Node ? c : document.createTextNode(c)); r.appendChild(td); });
      body.appendChild(r);
    });
    t.appendChild(body);
    return t;
  }
  // Flagstone stepping stones are one choice, not two.
  function named(option, said) {
    var n = el("span", option.name);
    if (option.match.test(said) && !(/^Flagstone/.test(option.name) && /stepping|stepper/i.test(said))) { n.appendChild(el("span", "In your plan", "pl-inplan")); }
    return n;
  }

  function list(steps) {
    var ol = el("ol", null, "pl-steps");
    steps.forEach(function (s) { var li = el("li"); li.appendChild(el("strong", s[0] + " ")); li.appendChild(document.createTextNode(s[1])); ol.appendChild(li); });
    return ol;
  }
  // A path is part of this plan: asked for, and not left out because the picture never got it.
  function hasPath(p) {
    var f = (p.prefs && p.prefs.features) || [], out = (p.estimate && p.estimate.features_out) || [];
    return f.indexOf("path_walkway") >= 0 && out.indexOf("path_walkway") < 0;
  }

  window.YardVizHowTo = {
    hasPath: hasPath,
    render: function (box, p) {
      var a = p.analysis || {}, grass = p.rebate && p.rebate.grass_sqft > 0;
      var said = (a.materials || []).concat((a.zones || []).map(function (z) { return z.design; })).join(". ");
      box.appendChild(el("h3", "The order that saves work"));
      box.appendChild(list(STEPS.filter(function (s, i) { return grass || (i !== 0 && i !== 4); })));
      if (hasPath(p)) {
        box.appendChild(el("h3", "Path: pick a material"));
        box.appendChild(table(["Material", "Look", "Do it yourself", "For 10 ft of a 4 ft wide path", "Good to know"], PATHS.map(function (o) {
          return [named(o, said), o.look, o.effort, o.needs, o.know];
        })));
        box.appendChild(el("h3", "Path: how to build it"));
        box.appendChild(list(PATH_STEPS));
      }
      box.appendChild(el("h3", "Edging: pick a material"));
      box.appendChild(table(["Edging", "Good for", "Good to know"], EDGES.map(function (o) { return [named(o, said), o.good, o.know]; })));
      box.appendChild(el("p", "Edging holds soil and gravel in place. It isn't waterproof, so leave a low spot where water can get out.", "pl-fine"));
      box.appendChild(el("h3", "Tips"));
      var ul = el("ul", null, "pl-tips");
      TIPS.forEach(function (t) { ul.appendChild(el("li", t)); });
      box.appendChild(ul);
      box.appendChild(el("p", "General guidance for a small, fairly level yard, not a construction plan. Your soil, slope and local rules can ask for something else, and the maker's instructions come first. " +
        "Sources: UC Master Gardeners, UC Integrated Pest Management, USA North 811, and paver, edging and home-improvement guides, checked December 29, 2026.", "pl-fine"));
    }
  };
})();
