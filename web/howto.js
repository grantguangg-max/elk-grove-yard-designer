// "Build it yourself" on the printable plan (ADR-0058): material options, steps and tips. Fixed text, no model call.
// Every figure has its source in docs/adr/0058-build-it-yourself.md. Change it there too.
(function () {
  "use strict";
  // Layers from the top down: [what to buy, inches, more inches (or 0), how it's drawn]. Loose material in cubic yards: sq ft x inches / 324.
  var PATHS = [
    { name: "Decomposed granite", match: /decomposed granite|\bDG\b/i, look: "Natural and soft underfoot. Rain soaks in.", effort: "Easiest",
      layers: [["decomposed granite", 2, 0, "granite"], ["base rock", 2, 0, "base"]], know: "Needs edging. Ask for stabilized granite where you walk often, so it tracks less." },
    { name: "Gravel", match: /\bgravel\b/i, look: "Casual, drains well.", effort: "Easiest",
      layers: [["gravel", 1.5, 0, "gravel"], ["crushed stone", 2.5, 0, "base"]], know: "Needs edging and fabric under the gravel. Hard for wheels and strollers." },
    { name: "Stepping stones", match: /stepping|stepper/i, look: "Informal, for a side path.", effort: "Easy, but heavy",
      stones: true, know: "Not for the main way to the door: the gaps are easy to trip on." },
    { name: "Concrete pavers", match: /pavers?\b/i, look: "Neat and even. Good for the main walk.", effort: "A few weekends",
      layers: [["pavers", 2, 0, "paver"], ["sand", 1, 0, "sand"], ["base rock", 4, 6, "base"]], know: "Rent a plate compactor. The base decides whether it stays flat." },
    { name: "Flagstone, set close", match: /flagstone|natural stone/i, look: "Natural stone, irregular joints.", effort: "Hardest",
      layers: [["stone", 2, 0, "stone"], ["sand", 1, 0, "sand"], ["base rock", 4, 6, "base"]], know: "Every stone is fitted by hand. Pick a rough surface that isn't slippery when wet." }
  ];
  var EDGES = [
    { name: "Steel", art: "steel", match: /steel/i, good: "Thin, strong line, straight or curved. Lasts long.", know: "Heavy. Bare steel rusts to brown." },
    { name: "Aluminum", art: "aluminum", match: /alumin/i, good: "Light, bends into curves, doesn't rust.", know: "Softer than steel: mowers and tires can bend it." },
    { name: "Plastic or bender board", art: "plastic", match: /plastic|bender/i, good: "Lowest cost, easy to cut and curve.", know: "Can lift or wave when it has too few stakes." },
    { name: "Brick or stone", art: "brick", match: /brick|stone edg|cobble/i, good: "Wide, classic edge a mower wheel can run on.", know: "More digging: it needs its own level base." }
  ];
  // say: what to do, in a line. more: the detail, behind "How to do it". lawn: only when the design replaces grass.
  var STEPS = [
    { phase: "Before you dig", tip: "Plant in fall if you can. Winter rain helps the roots settle.", steps: [
      { key: "city", lawn: true, title: "Wait for the City", say: "Want the lawn rebate? Don't remove or kill any grass until the City has approved your application and done the pre-inspection." },
      { key: "811", title: "Call 811", say: "It's free, and shows where pipes and cables run. Call at least two working days before you dig.", more: ["Mark your digging area in white. Dig by hand near the marks they leave."] },
      { key: "measure", title: "Measure and mark", say: "Compare your beds with this plan. Lay out the edges with a garden hose, then mark them." },
      { key: "water", title: "Check where water goes", say: "It must run away from the house, and must not collect in a bed that has a solid edge all around." }] },
    { phase: "Shape the yard", tip: "Order bulk mulch, rock and gravel by the cubic yard. Bags cost more for anything but small beds.", steps: [
      { key: "lawn", lawn: true, title: "Remove or cover the lawn", say: "Dig it out, or smother it under cardboard and wood chips.", art: "cover", more: [
        "To cover it: mow low, water, and dig the edges along the paving 3 in deep and 8 to 12 in wide. Spread 1 to 2 in of compost, then cardboard overlapping by 6 in, then 4 to 6 in of wood chips.",
        "A lawn that stays green in winter takes 1 to 3 months to die. Bermuda grass takes 3 to 8 months and can come back for two years.",
        "The City gives you 120 days to finish after approval. With a rebate, digging the grass out can be the safer choice."] },
      { key: "path", title: "Set the path and edging", say: "Do this before the plants go in, so nobody steps on them." },
      { key: "drip", title: "Put in the drip lines", say: "Run them once and look for leaks before you cover them." }] },
    { phase: "Plant and finish", tip: "Low-water plants still need regular water for their first one to two summers.", steps: [
      { key: "layout", title: "Set the pots out first", say: "Use the spacing on your shopping list. Look from the street and from the window, and move pots until you like it.",
        inside: "Use the spacing on your shopping list. Look from the house, the windows and the places you sit or walk, and move pots until you like it.", more: ["Measure from the center of one plant to the center of the next.", "Buy the plants last, when the beds are ready. Pots dry out fast in the driveway."] },
      { key: "plant", title: "Plant", say: "Dig wide, not deep, and water right away.", art: "hole", more: ["Dig each hole at least twice as wide as the pot and about 2 in less deep than its soil, so the plant sits slightly high. Put the same soil back, with nothing added."] },
      { key: "mulch", title: "Mulch", say: "Spread it 2 to 4 in deep. Keep it 6 in or more away from trunks and stems." }] }
  ];
  var PATH_STEPS = [
    ["Mark the width.", "3 ft is enough for one person, 4 ft for two side by side."],
    ["Dig.", "For pavers or flagstone, dig as deep as the base, 1 in of sand and the stone together: often 7 to 10 in. For decomposed granite or gravel, about 4 in."],
    ["Plan the slope.", "Let it fall 1/8 to 1/4 in per foot, away from the house."],
    ["Fill and compact the base.", "In layers of no more than 3 to 4 in. Wet it lightly and compact each layer before the next."],
    ["Set the edging.", "Strips are usually about 4 in high, with most of that in the ground. Follow the maker's stake spacing: some ask for a stake every 18 to 24 in. Where people walk across it, set the top level with the path so nobody trips."],
    ["Lay the surface.", "Under gravel, lay landscape fabric so it doesn't sink into the soil. Pavers and flagstone go on 1 in of loose, level sand. Compact decomposed granite damp, in passes."],
    ["Fill the joints and check.", "Sweep joint sand into dry pavers. Then run a hose: water should leave the path, and no stone should rock."]
  ];

  var art = window.YardVizArt;
  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function put(parent) { Array.prototype.slice.call(arguments, 1).forEach(function (n) { if (n) { parent.appendChild(n); } }); return parent; }
  // Flagstone stepping stones are one choice, not two.
  function inPlan(option, said) { return option.match.test(said) && !(/^Flagstone/.test(option.name) && /stepping|stepper/i.test(said)); }
  function tip(text) { var p = el("p", null, "pg-tip"); return put(p, el("strong", "Pro tip"), document.createTextNode(" " + text)); }
  function details(title, inside) { var d = el("details", null, "pg-more"); return put.apply(null, [d, el("summary", title)].concat(inside)); }

  // Cubic yards, rounded up so nobody runs short: to 0.05 for small amounts, to 0.1 from 1 up.
  function yards(sqft, inches) { var v = sqft * inches / 324, parts = v < 1 ? 20 : 10; return String(Math.ceil(v * parts - 1e-9) / parts); }
  function amounts(path, feet, wide) {
    var sqft = feet * wide;
    if (path.stones) { return [[Math.floor(feet * 12 / 30) + " to " + Math.ceil(feet * 12 / 27), "stones, 24 in wide or more and at least 1.5 in thick, 3 to 6 in apart"]]; }
    return path.layers.map(function (l) {
      if (l[3] === "paver" || l[3] === "stone") { return [Math.ceil(sqft * 1.1 - 1e-9) + " sq ft", l[0] + ", with 10% spare", l[3]]; }
      return [yards(sqft, l[1]) + (l[2] ? " to " + yards(sqft, l[2]) : "") + " cu yd", l[0] + ", " + l[1] + (l[2] ? " to " + l[2] : "") + " in deep", l[3]];
    });
  }

  // Pick a material, see the cut through it and what this length takes.
  function pathPicker(said) {
    var box = el("div", null, "pg-picker"), chips = el("div", null, "pg-chips"), panel = el("div", null, "pg-panel"), buy = el("ul", null, "pg-buy");
    var picked = Math.max(0, PATHS.findIndex(function (o) { return inPlan(o, said); })), buttons;
    var feet = el("input"), wide = el("select"), out = el("output"), sizes = el("div", null, "pg-sizes"), left = el("div"), right = el("div");
    feet.type = "range"; feet.min = 5; feet.max = 60; feet.step = 1; feet.value = 10;
    [["3", "3 ft, one person"], ["4", "4 ft, two side by side"]].forEach(function (w) { var o = el("option", w[1]); o.value = w[0]; wide.appendChild(o); });
    wide.value = "4";
    put(sizes, put(el("label"), put(el("span", "Path length: "), out), feet), put(el("label"), el("span", "Width"), wide));
    function count() {
      out.textContent = feet.value + " ft"; buy.textContent = "";
      amounts(PATHS[picked], Number(feet.value), Number(wide.value)).forEach(function (a) {
        var li = put(el("li"), el("strong", a[0]), el("span", a[1]));
        if (a[2]) { li.style.borderLeft = "10px solid " + art.FILL[a[2]]; li.style.paddingLeft = "10px"; }     // the color of its layer in the drawing
        put(buy, li);
      });
      wide.parentNode.hidden = !!PATHS[picked].stones;
    }
    function show() {
      var o = PATHS[picked];
      buttons.forEach(function (b, i) { b.setAttribute("aria-pressed", String(i === picked)); });
      left.textContent = "";
      put(left, o.stones ? art.stepping("Stepping stones from above, 3 to 6 inches apart") : art.section(o.layers.map(function (l) { return [l[0], l[1], l[3]]; }), "Cut through the path, top to bottom: " + o.layers.map(function (l) { return l[0]; }).join(", ")));
      right.textContent = "";
      put(right, put(el("p", null, "pg-name"), el("strong", o.name), inPlan(o, said) ? el("span", "In your plan", "pl-inplan") : null, el("span", o.effort, "pg-effort")), el("p", o.look), el("p", o.know, "pg-know"));
      count();
    }
    buttons = PATHS.map(function (o, i) { var b = el("button", o.name); b.type = "button"; b.addEventListener("click", function () { picked = i; show(); }); chips.appendChild(b); return b; });
    feet.addEventListener("input", count); wide.addEventListener("change", count);
    put(box, chips, put(panel, left, right), sizes, el("p", "You need about", "pg-need"), buy);
    show();
    return box;
  }

  // A path is part of this plan: asked for, and not left out because the picture never got it.
  function hasPath(p) {
    var f = (p.prefs && p.prefs.features) || [], out = (p.estimate && p.estimate.features_out) || [];
    return f.indexOf("path_walkway") >= 0 && out.indexOf("path_walkway") < 0;
  }

  // Ticks stay on this device. Nothing about the yard is stored, only which boxes are ticked.
  function ticks(id) {
    var key = "yv_plan_" + id, done = {};
    try { done = JSON.parse(localStorage.getItem(key)) || {}; } catch (e) { /* private window */ }
    return function (name, label, changed) {
      var box = el("input"); box.type = "checkbox"; box.checked = !!done[name]; box.setAttribute("aria-label", label);
      box.addEventListener("change", function () {
        if (box.checked) { done[name] = 1; } else { delete done[name]; }
        try { localStorage.setItem(key, JSON.stringify(done)); } catch (e) { /* the tick just isn't kept */ }
        if (changed) { changed(); }
      });
      return box;
    };
  }

  window.YardVizHowTo = {
    hasPath: hasPath, amounts: amounts, PATHS: PATHS, ticks: ticks,
    render: function (box, p, tick) {
      var a = p.analysis || {}, grass = p.rebate && p.rebate.grass_sqft > 0, pr = p.prefs || {}, front = pr.area === "front" || pr.photo_area === "front" && pr.area === "other", number = 0, progress = el("p", null, "pg-progress"), boxes = [];
      var said = (a.materials || []).concat((a.zones || []).map(function (z) { return z.design; })).join(". ").replace(/(?:decomposed )?(?:granite|gravel) mulch/gi, "mulch");      // that covers the beds, not the path
      function count() {
        var n = boxes.filter(function (b) { return b.checked; }).length;
        progress.textContent = !n ? boxes.length + " steps. Tick them off as you go." : n === boxes.length ? "All " + n + " steps done. Enjoy your yard!" : n + " of " + boxes.length + " steps done.";
      }
      box.appendChild(progress);
      STEPS.forEach(function (ph, i) {
        var sec = el("section", null, "pg-phase pg-phase-" + (i + 1)), list = el("ol", null, "pg-steps");
        ph.steps.filter(function (s) { return grass || !s.lawn; }).forEach(function (s) {
          var li = el("li"), body = el("div"), b = tick("step-" + s.key, "Done: " + s.title, count);
          number += 1; boxes.push(b);
          put(body, el("h4", number + ". " + s.title), el("p", !front && s.inside ? s.inside : s.say));
          var pic = art.step(s.key); pic.setAttribute("class", "pg-icon");
          if (s.more) {
            put(body, details("How to do it", [s.art === "hole" ? art.hole() : s.art === "cover" ? put(el("div", null, "pg-cover"), art.section([["wood chips", 5, "chips"], ["cardboard", 0.4, "cardboard"], ["compost", 1.5, "compost"]], "Covering a lawn, top to bottom: wood chips, cardboard, compost, old lawn"), put(el("ul"), el("li", "4 to 6 in of wood chips"), el("li", "Cardboard, overlapping by 6 in"), el("li", "1 to 2 in of compost"), el("li", "Your old lawn"))) : null]
              .concat(s.more.map(function (t) { return el("p", t); }))));
          }
          put(list, put(li, pic, body, b));
        });
        put(box, put(sec, el("h3", ph.phase), list, tip(ph.tip)));
      });
      count();
      if (hasPath(p)) {
        put(box, el("h3", "Pick your path"), pathPicker(said));
        var ol = el("ol", null, "pl-steps");
        PATH_STEPS.forEach(function (s) { ol.appendChild(put(el("li"), el("strong", s[0] + " "), document.createTextNode(s[1]))); });
        put(box, details("How to build it, in " + PATH_STEPS.length + " steps", [ol]));
      }
      var edges = el("div", null, "pg-edges");
      EDGES.forEach(function (o) {
        put(edges, put(el("div"), art.edge(o.art), put(el("h4", o.name), inPlan(o, said) ? el("span", "In your plan", "pl-inplan") : null), el("p", o.good), el("p", o.know, "pg-know")));
      });
      put(box, el("h3", "Pick your edging"), edges, el("p", "Edging holds soil and gravel in place. It isn't waterproof, so leave a low spot where water can get out.", "pl-fine"));
      put(box, put(el("p", null, "pg-pro"), el("strong", "Call a licensed contractor "), document.createTextNode("for retaining walls, gas or house wiring, large trees, or water that runs toward the house.")));
      box.appendChild(el("p", "General guidance for a small, fairly level yard, not a construction plan. Your soil, slope and local rules can ask for something else, and the maker's instructions come first. " +
        "Sources: UC Master Gardeners, UC Integrated Pest Management, USA North 811, and paver, edging and home-improvement guides, checked December 29, 2026.", "pl-fine"));
    }
  };
})();
