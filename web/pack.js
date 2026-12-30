// The printable rebate pack (ADR-0073): a planting sketch, the City's plant coverage worksheet and notes for its application form, on pages of their own.
// It says what the plan already knows. Name, address and account number are lines to fill in by hand: we don't ask for them.
(function () {
  "use strict";
  var FORM = "https://cityofsacramento.gov/utilities/water-conservation/rebates/outdoor-rebates/grass-conversion";
  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function n0(v) { return Number(v).toLocaleString("en-US"); }
  function put(parent) { Array.prototype.slice.call(arguments, 1).forEach(function (n) { parent.appendChild(n); }); return parent; }
  function table(heads, rows, cls) {
    var t = el("table", null, "pl-table " + (cls || "")), h = el("thead"), hr = el("tr"), b = el("tbody");
    heads.forEach(function (x) { hr.appendChild(el("th", x)); }); if (heads.length) { h.appendChild(hr); t.appendChild(h); }
    rows.forEach(function (r) { var tr = el("tr"); r.forEach(function (c) { var td = el("td"); if (c && c.nodeType) { td.appendChild(c); } else { td.textContent = c; } tr.appendChild(td); }); b.appendChild(tr); });
    t.appendChild(b); return t;
  }
  function name(botanical, common, warn) {
    var s = el("span"); s.appendChild(document.createTextNode(botanical || common)); if (botanical) { s.appendChild(el("span", common, "pk-common")); } if (warn) { s.appendChild(el("span", warn, "pl-warn")); } return s;
  }
  // What still has to be right before the pack goes to the City.
  function todo(p, o) {
    var out = (p.rebate.checks || []).filter(function (c) { return !c.ok; }).map(function (c) { return c.label + ". " + c.detail; });
    if (!o.layout) { out.unshift(o.why ? "Draw the sketch by hand: our map works for front yards only for now. The list on page 2 has what the City asks for." : "Measure your front yard, so page 2 can show the sketch."); }
    return out;
  }
  function page(title, part) { var s = el("section", null, "pl-page pk-page"); s.appendChild(el("p", "YardViz · Draft for a City of Sacramento lawn rebate application · " + part, "pl-brand")); s.appendChild(el("h2", title, "pl-h2-big")); return s; }
  function blank(hint) { var s = el("span", null, "pk-line"); s.appendChild(el("small", hint)); return s; }
  // Plants drawn in the strip by the street: an area of its own for the City.
  function strip(all, plants) {
    var n = {}; if (!all) { return ""; }
    all.out.placed.forEach(function (q) { if (q.y > all.y.D) { n[q.key] = (n[q.key] || 0) + 1; } });
    return Object.keys(n).map(function (k) { return n[k] + " " + plants[k].name; }).join(", ");
  }
  function blanks() { return table([], [["Name", ""], ["Property address", ""], ["City water account number", ""]], "pk-blanks"); }

  function render(box, p, o) {
    var reb = p.rebate || {}, a = p.analysis || {}, lab = (p.prefs || {}).labels || {}, shop = p.shopping || {}, plants = shop.plants || [], known = {};
    box.textContent = "";
    if (!(reb.grass_sqft > 0) || o.rough) {
      box.appendChild(put(page("Lawn rebate pack", "not for this design"), el("p", o.rough ? "We left out the rebate pack. " + o.rough + ", so we can't tell what the design replaces." : "This design keeps your lawn (or the yard has none), so there is no grass to replace for the City's rebate.")));
      return;
    }
    (a.plants || []).forEach(function (pl) { known[pl.name] = pl; });

    var one = page("Start here", "Part 1 of 3: the application"), fixes = todo(p, o);
    if (Date.now() >= Date.UTC(2027, 2, 1, 8)) { one.appendChild(el("p", "The City's application deadline of February 28, 2027 has passed. Check the City's page for a new round first.", "pl-warn-note")); }
    if (fixes.length) {
      var f = el("div", null, "pk-fix"), fl = el("ul"); f.appendChild(el("h3", "Before you apply")); fixes.forEach(function (t) { fl.appendChild(el("li", t)); }); f.appendChild(fl);
      if (!o.layout && !o.why) { var go = el("a", "Type my measurements", "button"); go.href = o.home + "&map"; go.addEventListener("click", function (e) { e.preventDefault(); window.location.href = "/plan.html" + o.home + "&map"; window.location.reload(); }); f.appendChild(go); }
      if ((reb.worksheet || []).some(function (w) { return w.thirsty; }) && o.home !== "#sample") { var swap = el("a", "Choose other plants", "button"); swap.href = "/design.html" + o.home + "&plants"; f.appendChild(swap); f.appendChild(el("p", "It opens your design at “Change the plants”. Swapping them makes a new version of the design, and uses one of today's designs.", "pl-fine")); }
      one.appendChild(f);
    }
    one.appendChild(blanks());
    one.appendChild(el("h3", "What to send"));
    var send = el("ul", null, "pk-boxes");
    ["The City's application form, filled in and signed. Your notes for it are below.", "Photos of the grass as it is today, all of it, taken before any work", "The landscape plan sketch (part 2)", "The plant coverage worksheet (part 3). Use a separate one for each area", "If you don't own the home: the owner's approval letter"].forEach(function (t) { send.appendChild(el("li", t)); });
    one.appendChild(send);
    one.appendChild(el("h3", "Notes for the form"));
    one.appendChild(table(["The form asks", "From your plan"], [
      ["Area of grass to replace", "About " + n0(reb.grass_sqft) + " sq ft. This is an estimate: measure the grass (length × width) and use your own number here and in part 3."],
      ["Where", lab.area || "Front yard"], ["What is there now", "Grass lawn"],
      ["How it is watered now", blank("Sprinklers, drip or by hand")], ["Watering schedule now", blank("Days and minutes in spring, summer and fall")], ["Irrigation timers", blank("Yes or no")],
      ["Your plan", (a.design_summary || "") + ((a.materials || []).length ? " Materials: " + a.materials.join("; ") + "." : "")],
      ["New watering", "You choose: drip irrigation with a WaterSense smart controller, or watering by hand."],
      ["Finished by", "Your own date, within 120 days of the City's approval."]], "pk-form"));
    var rule = el("p", null, "pk-stop"); put(rule, el("strong", "Keep the grass until the City approves. "), document.createTextNode("Removing or killing it before the approval and the pre-inspection can cost you the rebate. Apply by February 28, 2027. Funds are limited, first come, first served.")); one.appendChild(rule);
    one.appendChild(el("p", "After the work: send itemized receipts and a photo within 120 days of the approval. Each receipt needs the store's name, the date, what you bought, the amount and how you paid. A contractor lists labor on its own line. Then book the City's final inspection: it pays only after the work has passed.", "pk-about"));
    one.appendChild(el("h3", "Other things the City asks"));
    var asks = el("ul", null, "pk-boxes");
    ["Your phone, email and mailing address, and whether you are the owner, the manager or someone else", "Whether you want its Landscape Design Assistance Program. A yes means one more form",
     "To answer within two weeks if it needs more papers", "To ask for more time early if 120 days won't be enough", "To keep the new landscape for at least five years",
     "A licensed C-27 landscaper, if you want any labor paid back"].forEach(function (t) { asks.appendChild(el("li", t)); });
    one.appendChild(asks);
    var where = el("p", null, "pl-fine"), link = el("a", "the City's grass conversion page"); link.href = FORM; link.rel = "noopener";
    put(where, document.createTextNode("The form and the current rules are on "), link, document.createTextNode(". Questions: 916-808-1337, riverfriendly@cityofsacramento.org.")); one.appendChild(where);
    box.appendChild(one);

    var two = page("Landscape plan sketch", "Part 2 of 3"), M = window.YardVizMap, counts = {}, all = null;
    if (o.layout) {
      all = M.layout(o.layout, p); all.out.placed.forEach(function (q) { counts[q.key] = (counts[q.key] || 0) + 1; });
      two.appendChild(el("p", (lab.area || "Front yard") + ", drawn to scale from the homeowner's tape measurements, seen from above. Numbers are the plants in the legend. Circles are full-grown widths.", "pk-about"));
      var hold = el("div", null, "pk-sketch"); hold.appendChild(M.draw(all.y, plants, all.out.placed, M.colors(plants))); two.appendChild(hold);
    } else { two.appendChild(el("p", "No sketch yet. The City asks for a drawing with measurements, the place of every plant and a legend. Draw the yard from above, write its measurements along the edges, and mark every plant with its number from this list.", "pk-about")); two.appendChild(el("div", null, "pk-empty")); }
    two.appendChild(el("h3", "Legend"));
    two.appendChild(table(["No.", "Plant", "How many", "Full-grown width", "Water"], plants.map(function (pl, i) {
      var seed = pl.container === "seed", onMap = o.layout && M.mapped(pl);
      return [String(i + 1), name(pl.botanical_name, pl.name, o.layout && !onMap ? "Not drawn: " + (seed ? "seed scattered between the plants" : pl.where || "see the plan") : ""), seed ? pl.quantity + (pl.quantity === 1 ? " packet" : " packets") : String(onMap ? counts[i] || 0 : pl.quantity), pl.mature_width_ft + " ft", (known[pl.name] || {}).water || "to be confirmed"];
    }), "pk-legend"));
    var ground = (shop.materials || []).filter(function (m) { return /mulch|gravel|granite|stone|paver|rock|boulder|drip|edging/i.test(m.item); }).map(function (m) { return m.item; });
    if (ground.length) { two.appendChild(el("p", "Ground and materials: " + ground.join("; ") + ".", "pk-about")); }
    two.appendChild(el("p", "A suggested layout for a straight yard, not a survey. If you change a plant or a number, change it in part 3 too.", "pl-fine"));
    box.appendChild(two);

    var three = page("Plant coverage worksheet", "Part 3 of 3");
    three.appendChild(el("p", "The same columns as the City's worksheet. Copy them onto its form, or ask the City whether it takes this page.", "pk-about"));
    var mark = el("p", null, "pk-stop"), street = strip(all, plants);
    put(mark, el("strong", "Preliminary: count only what stands where the grass is now. "), document.createTextNode("This list has every plant in the design. Plants and tree branches outside the old grass don't count, so lower the quantities in C for plants in beds you already have, then add up again." +
      (street ? " The strip by the street is an area of its own. It has " + street + ": take them out here, and if that strip is grass now, give it its own worksheet." : "")));
    three.appendChild(mark);
    three.appendChild(blanks());
    three.appendChild(table(["A. Plant name (botanical)", "B. Coverage value", "C. Quantity", "D. Total (B × C)", "E. Source"], (reb.worksheet || []).map(function (w) {
      var warn = w.eligible ? "" : w.seed && !w.unchecked && !w.thirsty ? "Seed: not counted. Ask the City if it can be" : w.unchecked ? "Water use not confirmed: not counted yet" : (w.water || "not rated") + " water: not counted";
      return [name(w.botanical_name, w.name, warn), w.each_sqft + " sq ft", w.seed ? w.quantity + (w.quantity === 1 ? " packet" : " packets") : String(w.quantity), w.eligible ? n0(w.total_sqft) + " sq ft" : "0", el("span", "City list, page ____", "pk-source")];
    }), "pk-sheet"));
    three.appendChild(table([], [["F. Total plant coverage", n0(reb.coverage_sqft) + " sq ft"], ["G. Grass conversion area", n0(reb.grass_sqft) + " sq ft (estimate: use your measured number)"],
      ["H. Coverage of the converted area (F ÷ G × 100), preliminary", (reb.coverage_pct === null || reb.coverage_pct === undefined ? "—" : reb.coverage_pct + "%") + ". The City asks for at least " + (reb.coverage_target || 60) + "%"]], "pk-totals"));
    three.appendChild(el("p", "Column E: the City wants a source for each plant's water use and width. Look each one up on the City's River Friendly plant list and write its page number. If a width there differs from ours, use the City's and work out B again: width × width × 0.7854. For a plant that isn't on its list, name another source, such as WUCOLS (Region 2) for the water use.", "pl-fine"));
    three.appendChild(el("footer", "Made with YardViz to help you prepare. YardViz isn't part of the City. The City decides who qualifies and how much it pays. Rebate facts checked December 30, 2026 · yardviz.com", "pl-foot"));
    box.appendChild(three);
  }
  window.YardVizPack = { render: render, todo: todo };
})();
