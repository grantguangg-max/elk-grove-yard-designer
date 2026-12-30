// Printable plan for Project Pass holders (ADR-0016). Plain JavaScript.
// Reads /api/designs/<id>/plan and lays it out for printing.
(function () {
  "use strict";
  // From the City's terms, checked December 26, 2026 (ADR-0033).
  var ELIGIBLE_COSTS = "The City pays back planting, weed barrier, mulch and irrigation materials, plus at most $800 of labor by a licensed C-27 landscaper. Boulders, border materials, soil amendments, seeds and tools aren't covered. Funds are limited, first come, first served.";
  var $ = function (sel) { return document.querySelector(sel); };
  var m = /^#d=([0-9a-f]{32})(&map|&pack)?$/.exec(window.location.hash);      // &map: straight to the planting map. &pack: only the rebate pack (ADR-0073)
  var sample = /^#sample(&pack)?$/.test(window.location.hash);

  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function money(n) { return "$" + Number(n).toLocaleString("en-US"); }
  // "1 cubic yard", not "1 cubic yards".
  function unit(m) { var u = String(m.unit || ""); return Number(m.quantity) !== 1 ? u : u.replace(/\b(yard|ton|roll|bag|kit|piece|pallet)s\b/i, "$1").replace(/\bfeet\b/i, "foot"); }
  function num(n) { var v = Number(n); return Math.round(v) === v ? String(v) : v.toFixed(1); }
  function row(cells) {
    var tr = el("tr");
    cells.forEach(function (c) { var td = el("td"); if (c instanceof Node) { td.appendChild(c); } else { td.textContent = c; } tr.appendChild(td); });
    return tr;
  }
  function track(name) {
    try { fetch("/api/event", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name }), keepalive: true }).catch(function () {}); } catch (e) { /* ignore */ }
  }
  function fail(text, button, href) {
    $("#pl-loading").hidden = true;
    $("#pl-locked").hidden = false;
    $("#pl-locked-text").textContent = text;
    if (button) { $("#pl-locked-btn").textContent = button; }
    if (href) { $("#pl-locked-btn").href = href; }
  }

  if (sample) {
    // A public sample of what the Pass delivers, for an example yard (no sign-in).
    $("#pl-back").href = "/#pricing";
    $("#pl-back").textContent = "← Back to pricing";
    $("#pl-sample").hidden = false;
    $(".pl-brand").textContent = "YardViz · Sample yard plan";
    fetch("/examples/sample-plan.json").then(function (r) { return r.json(); }).then(render)
      .catch(function () { fail("The sample plan didn't load. Please try again."); });
    return;
  }
  if (!m) { return fail("Open a design first, then choose “Open my project plan”."); }
  var id = m[1];
  $("#pl-back").href = "/design.html#d=" + id;

  var beds = 0;      // measured with a tape for the planting map (ADR-0062)
  window.YardVizMap.load(id, function (status, body) {
    if (status === 401) { window.location.href = "/design.html"; return; }
    if (status === 402) { fail(body.error, "Get the Project Pass", "/design.html#d=" + id); return; }
    fail(body.error || "Something went wrong. Please try again.", "Back to my design", "/design.html#d=" + id);
  }).then(function (p) { beds = window.YardVizMap.beds(id); render(p); }).catch(function (e) { if (e.message !== "plan") { fail("Something went wrong. Please try again.", "Back to my design", "/design.html#d=" + id); } });

  // Why the ballpark counts more ground than the beds on the shopping list.
  function under(p, shop) {
    var e = p.estimate || {}, all = Number(e.planted_sqft) || 0, names = { patio_seating: "patio", path_walkway: "walk", vegetable_beds: "vegetable beds", fire_pit: "fire pit", seat_walls: "seat walls", fountain: "fountain", synthetic_turf: "turf" };
    var on = (p.prefs.features || []).filter(function (f) { return names[f] && (e.features_out || []).indexOf(f) < 0; }).map(function (f) { return names[f]; });
    if (e.measured || !(all > shop.bed_sqft)) { return ""; }
    var why = (on.length ? ["the ground for the " + (on.length > 1 ? on.slice(0, -1).join(", ") + " and " : "") + on[on.length - 1]] : []).concat(p.prefs.change && p.prefs.change !== "makeover" ? ["the planting that stays"] : []);
    return why.length ? " The cost counts about " + all.toLocaleString("en-US") + " sq ft, because it includes " + why.join(" and ") + "." : "";
  }

  function render(p) {
    if (!sample) { track("plan_opened"); }
    var lab = (p.prefs && p.prefs.labels) || {}, a = p.analysis || {}, e = p.estimate || {}, shop = p.shopping || {}, reb = p.rebate || {};
    document.title = (lab.area || "Yard") + " plan: " + (lab.style || "") + " | YardViz";
    $("#pl-title").textContent = (lab.area || "Yard") + ": " + (lab.style || "");
    $("#pl-meta").textContent = ["About " + Number(p.prefs.sqft).toLocaleString() + " sq ft" + (e.measured ? " in the photo, " + Number(shop.bed_sqft).toLocaleString("en-US") + " sq ft of beds measured" : ""), "Budget: " + (lab.budget || "—"),
      "Made " + new Date(p.created_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })].join(" · ");
    $("#pl-before").src = p.before_url;
    $("#pl-after").src = p.after_url;
    $("#pl-dl-before").href = p.download_before;
    $("#pl-dl-after").href = p.download_after;
    $("#pl-dl-before").hidden = $("#pl-dl-after").hidden = sample;
    var rough = p.prefs.not_home ? "The photo doesn't look like a home yard" : p.prefs.highlighted ? "The photo shows little ground to plant" : "";
    $("#pl-not-home").hidden = !rough;
    $("#pl-rough-why").textContent = rough;
    $("#pl-summary").textContent = a.design_summary || "";
    var zones = $("#pl-zones");
    (a.zones || []).forEach(function (z) {
      var li = el("li"), b = el("strong", z.where.charAt(0).toUpperCase() + z.where.slice(1) + ": ");
      li.appendChild(b); li.appendChild(document.createTextNode(z.design)); zones.appendChild(li);
    });
    (a.materials || []).forEach(function (t) { $("#pl-materials-plan").appendChild(el("li", t)); });
    $("#pl-range").textContent = e.low ? money(e.low) + " – " + money(e.high) : "";
    // v24.1: the same budget comparison as the result page.
    var theBudget = "the budget (" + String(e.budget || "").replace(/^Under /, "under ") + ")";
    var budgetText = !e.budget_status ? ""
      : e.budget_status === "within" ? "Fits " + theBudget + "."
      : e.budget_status === "partial" ? "Only " + money(e.low) + " – " + money(e.budget_max) + " of this range fits " + theBudget +
        ", so the plan below starts with a first phase."
      : e.budget_status === "edge" ? "Only the lowest estimate fits " + theBudget + ", so the plan below starts with a first phase."
      : "Over " + theBudget + " by at least " + money(e.budget_gap_min) + ", so the plan below starts with a first phase.";
    $("#pl-budget").textContent = budgetText;
    $("#pl-budget").hidden = !budgetText;
    (p.estimate_parts || []).forEach(function (part) { $("#pl-parts").appendChild(row([part.label, money(part.low) + " – " + money(part.high)])); });
    var sum = function (key) { return (p.estimate_parts || []).reduce(function (n, part) { return n + part[key]; }, 0); };
    var rounded = (p.estimate_parts || []).length > 1 && (sum("low") !== e.low || sum("high") !== e.high);
    // The page's words about a first phase are the plan's own, written for the photo's price.
    if (e.measured && !a.phasing) { $("#pl-budget").textContent = budgetText.replace(", so the plan below starts with a first phase", ""); }
    $("#pl-cost-note").textContent = (e.measured && e.photo_low ? "This follows the beds you measured. From the photo alone it was " + money(e.photo_low) + " – " + money(e.photo_high) + ". " : "") + (rounded ? "Each line is rounded, so together they can differ a little from the total. " : "") + (e.note || "");
    $("#pl-care").textContent = a.care || "";
    if (a.phasing) { $("#pl-phasing").hidden = false; $("#pl-phasing").textContent = "Doing it in phases: " + a.phasing; }

    var known = {}, tick = window.YardVizHowTo.ticks(p.id || "sample"), art = window.YardVizArt, photos = window.YardVizPhotos, buys = shop.plants || [], bought = [];
    (a.plants || []).forEach(function (pl) { known[pl.name] = pl; });
    function shopped() {
      var n = bought.filter(function (b) { return b.checked; }).length, total = buys.reduce(function (t, pl) { return t + (pl.container === "seed" ? 0 : Number(pl.quantity) || 0); }, 0);
      $("#pl-count").textContent = n ? n + " of " + bought.length + " things bought." : total + " plants" + (shop.bed_sqft ? " for about " + Number(shop.bed_sqft).toLocaleString("en-US") + " sq ft of beds" : "") + ". Tick things off as you buy them.";
    }
    function pick(name) { var b = tick("buy-" + name, "Bought: " + name, shopped); bought.push(b); return b; }
    buys.forEach(function (pl) {
      var li = el("li"), pic = el("div", null, "pg-pic"), of = known[pl.name] || {}, look = pl.look || {}, facts = el("ul", null, "pg-facts");
      pic.appendChild(photos.plant(look, function () { return art.plant(look); }));
      pic.appendChild(el("span", pl.container === "seed" ? "Seed" : "× " + num(pl.quantity), "pg-qty"));
      li.appendChild(pic);
      var head = el("h4"); head.appendChild(document.createTextNode(pl.name)); if (pl.botanical_name) { head.appendChild(el("span", pl.botanical_name, "pl-bot")); }
      li.appendChild(head);
      if (of.why) { li.appendChild(el("p", of.why)); }
      [["Buy", pl.container === "seed" ? (Number(pl.quantity) === 1 ? "1 packet" : num(pl.quantity) + " packets") : pl.container],
       pl.spacing_ft ? ["Space", num(pl.spacing_ft) + " ft apart"] : ["Grows", num(pl.mature_width_ft) + " ft wide"],
       ["Water", of.water], ["Flowers", look.months], ["Goes in", pl.where]].forEach(function (f) {
        if (!f[1]) { return; }
        var x = el("li"); x.appendChild(el("span", f[0])); x.appendChild(el("strong", f[1])); facts.appendChild(x);
      });
      li.appendChild(facts);
      if (pl.by_size > pl.quantity) { li.appendChild(el("p", num(pl.quantity) + " fit your measured yard at full size. By the square feet alone it would be " + num(pl.by_size) + ".", "pg-fit")); }
      li.appendChild(pick(pl.name));
      $("#pl-plants").appendChild(li);
    });
    $("#pl-beds").textContent = shop.bed_sqft ? (!sample && beds ? "Quantities follow your own measurements: about " : "Quantities are worked out for about ") + Number(shop.bed_sqft).toLocaleString("en-US") +
      " sq ft of beds, so full-grown plants fill most of them. " + (!sample && beds ? "The ballpark cost follows them too." : "The ballpark cost comes from the size of the yard too, and leaves room for this many plants.") + under(p, shop) + (!sample && beds ? "" : " Measure your beds before you buy: a bed half that size needs half the plants.") + " Spacing is from the center of one plant to the center of the next." + ((shop.no_room || []).length ? " Left out, because there is no room at full size: " + shop.no_room.join(", ") + "." : "") : "";
    $("#pl-beds").hidden = !shop.bed_sqft;
    (shop.materials || []).forEach(function (mt) {
      var li = el("li"); li.appendChild(art.material(mt.item));
      var what = el("span", mt.item); if (mt.note) { what.appendChild(el("small", mt.note)); } li.appendChild(what); li.appendChild(el("strong", num(mt.quantity) + " " + unit(mt))); li.appendChild(pick(mt.item));
      $("#pl-mats").appendChild(li);
    });
    $("#pl-mats-box").hidden = !(shop.materials || []).length;
    $("#pl-photos").hidden = !photos.some(buys);
    if (buys.length) { shopped(); } else { $("#pl-count").textContent = "No plants listed for this design."; }
    if ((shop.tips || []).length) {
      var tips = el("ul");
      shop.tips.forEach(function (t) { tips.appendChild(el("li", t)); });
      $("#pl-tips").className = "pg-tip"; $("#pl-tips").appendChild(el("strong", "Pro tips")); $("#pl-tips").appendChild(tips);
    }

    // The map needs a sidewalk and a house wall to measure from, so front yards only for now.
    // Every plan has the section, so nobody looks for a map that isn't there without a word (ADR-0062).
    var why = window.YardVizMap.missing(p), toMap = $("#pl-to-map");
    if (why) { $("#pl-map-box").appendChild(el("p", why, "pg-progress")); $("#pl-map").className = "pl-no-map"; }
    else { window.YardVizMap.mount($("#pl-map-box"), p, sample); }
    toMap.hidden = !!why;
    if (!sample) { toMap.textContent = beds ? "See my planting map" : "Draw my planting map"; }
    toMap.addEventListener("click", function (e) { e.preventDefault(); $("#pl-map").scrollIntoView({ behavior: "smooth" }); });      // the address keeps the design's id

    var guide = $("#pl-to-guide");
    guide.hidden = !!why; guide.href = "/plant.html#" + (sample ? "sample" : "d=" + id);

    window.YardVizHowTo.render($("#pl-howto"), p, tick);

    var box = $("#pl-rebate");
    // v24.1: after the City's Feb 28, 2027 deadline, say so before any figure.
    if (reb.grass_sqft > 0 && Date.now() >= Date.UTC(2027, 2, 1, 8)) {
      box.appendChild(el("p", "The City's application deadline of February 28, 2027 has passed. Check the City's grass conversion page for a new round before you count on a rebate.", "pl-warn-note"));
    }
    if (reb.grass_sqft > 0) {
      var open = el("a", "Open the printable rebate pack", "button"), about = el("p", "Three parts to attach or copy from: a planting sketch with its legend, the plant coverage worksheet, and notes for the application form.");
      open.href = "#" + (sample ? "sample" : "d=" + id) + "&pack"; open.id = "pl-open-pack"; about.className = "pk-lead"; box.appendChild(about); box.appendChild(open);
      var t = el("table", null, "pl-table pl-rebate-table"), body = el("tbody");
      body.appendChild(row(["Grass this design replaces (estimate)", "about " + Number(reb.grass_sqft).toLocaleString() + " sq ft"]));
      body.appendChild(row(["Possible City of Sacramento rebate", "up to " + money(reb.estimate) + " of eligible costs ($2.50 per sq ft, $5,000 cap)"]));
      t.appendChild(body); box.appendChild(t);

      if ((reb.checks || []).length) {
        box.appendChild(el("h3", "The City's project rules: how this design measures up"));
        var checks = el("ul", null, "pl-checks");
        reb.checks.forEach(function (c) {
          var li = el("li", null, c.ok ? "ok" : "fix");
          li.appendChild(el("span", c.ok ? "Meets" : "Fix first", "pl-check-tag"));
          var txt = el("span");
          txt.appendChild(el("strong", c.label + ". "));
          txt.appendChild(document.createTextNode(c.detail));
          li.appendChild(txt);
          checks.appendChild(li);
        });
        box.appendChild(checks);
      }

      if ((reb.worksheet || []).length) {
        box.appendChild(el("h3", "Plant coverage worksheet (draft)"));
        var ws = el("table", null, "pl-table pl-worksheet"), head = el("thead"), wb = el("tbody");
        head.appendChild(row(["Plant (botanical name)", "Coverage each", "Qty", "Total coverage"]));
        head.querySelectorAll("td").forEach(function (td) { var th = el("th", td.textContent); td.replaceWith(th); });
        ws.appendChild(head);
        reb.worksheet.forEach(function (w) {
          var nm = document.createElement("span");
          nm.appendChild(document.createTextNode(w.botanical_name || w.name));
          if (w.botanical_name) { nm.appendChild(el("span", w.name, "pl-bot")); }
          if (!w.eligible) {
            nm.appendChild(el("span", w.seed && !w.unchecked && !w.thirsty ? "seed: not counted, ask the City" : w.unchecked ? "water use to be confirmed in WUCOLS, Region 2: not counted yet"
              : (w.water || "not rated") + " water: not eligible", "pl-warn"));
          }
          wb.appendChild(row([nm, w.each_sqft + " sq ft", w.seed ? w.quantity + (w.quantity === 1 ? " packet" : " packets") : String(w.quantity), w.eligible ? w.total_sqft + " sq ft" : "(not counted)"]));
        });
        wb.appendChild(row(["Total plant coverage", "", "", Number(reb.coverage_sqft).toLocaleString() + " sq ft"]));
        wb.appendChild(row(["Grass (lawn) conversion area", "", "", Number(reb.grass_sqft).toLocaleString() + " sq ft"]));
        wb.appendChild(row(["Coverage of the converted area (preliminary)", "", "", (reb.coverage_pct === null ? "—" : reb.coverage_pct + "%") + " (City minimum " + (reb.coverage_target || 60) + "%)"]));
        ws.appendChild(wb);
        box.appendChild(ws);
        box.appendChild(el("p", "Coverage each = the area a plant covers at its mature width. The City's worksheet asks for a source for each plant's water use and spread, such as the City's River Friendly plant list; check our widths against it. It can pass 100% because mature plants overlap. Only plants where the grass is now count: leave out the ones in beds you already have. Separate areas are judged separately.", "pl-fine"));
      }
      box.appendChild(el("h3", "Steps, in order"));
      var ol = el("ol", null, "pl-steps");
      ["Check your water bill: only City of Sacramento water customers qualify.",
       "Apply by February 28, 2027 with lawn photos, the plant coverage worksheet and the City's landscape plan sketch. The sketch needs measurements, the place of every plant and a legend. For a front yard you've measured, the rebate pack has a draft.",
       "Wait for approval and the pre-inspection before removing any grass. Keep the lawn in place and maintained until then.",
       "Do the work within 120 days of approval: water-wise plants and mulch (no artificial turf), and a smart irrigation controller unless you hand-water.",
       "Send itemized receipts and a photo, then book the final inspection. The rebate check usually comes within about 12 weeks of it."
      ].forEach(function (s) { ol.appendChild(el("li", s)); });
      box.appendChild(ol);
      box.appendChild(el("p", ELIGIBLE_COSTS, "pl-fine"));
      box.appendChild(el("p", "Questions: City of Sacramento rebate team, 916-808-1337, riverfriendly@cityofsacramento.org.", "pl-fine"));
    } else if (rough) {
      box.appendChild(el("p", "We left out the rebate figures. " + rough + ", so we can't tell what the design replaces. The City decides which properties can apply."));
    } else {
      box.appendChild(el("p", "This design keeps your lawn (or the yard has none), so it doesn't replace grass for the City's rebate. Choose “Replace all of the lawn” or “Replace part of the lawn” for a rebate-ready version."));
    }
    $("#pl-loading").hidden = true;
    $("#pl-actions").hidden = false;
    $("#pl-doc").hidden = false;
    window.YardVizPack.render($("#pl-pack"), p, { layout: !why && (sample ? p.yard : window.YardVizMap.saved(p.id)), why: why, rough: rough, home: "#" + (sample ? "sample" : "d=" + id) });
    var pack = $("#pl-to-pack"); pack.hidden = !(reb.grass_sqft > 0) || !!rough;
    var packed = false;
    function which() {
      var on = /&pack$/.test(window.location.hash); if (on && !sample && !packed && !pack.hidden) { packed = true; track("rebate_pack_opened"); } document.body.classList.toggle("pk-on", on); $("#pl-pack").hidden = !on;
      $("#pl-print").textContent = on ? "Print or save the rebate pack" : "Print or save as PDF";
      pack.textContent = on ? "Back to the full plan" : "Rebate pack"; pack.href = "#" + (sample ? "sample" : "d=" + id) + (on ? "" : "&pack");
      return on;
    }
    window.addEventListener("hashchange", function () { which(); window.scrollTo(0, 0); });
    which(); cardify();
    if (!why && m && m[2] === "&map") {
      // The pictures above push the map down while they load, so go there again once they have their size, unless the reader has moved.
      var moved = false, there = function () { if (!moved) { $("#pl-map").scrollIntoView(); } };
      ["wheel", "touchmove", "keydown", "mousedown"].forEach(function (n) { window.addEventListener(n, function () { moved = true; }, { once: true, passive: true }); });
      ["#pl-before", "#pl-after"].forEach(function (s) { $(s).addEventListener("load", there, { once: true }); });
      there();
    }
  }

  // v24: on phones, tables with a header row read as cards: each cell shows its column name.
  function cardify() {
    document.querySelectorAll("table.pl-table").forEach(function (table) {
      var heads = Array.prototype.map.call(table.querySelectorAll("thead th"), function (th) { return th.textContent; });
      if (!heads.length) { return; }
      table.classList.add("pl-cards");
      table.querySelectorAll("tbody tr").forEach(function (tr) {
        Array.prototype.forEach.call(tr.children, function (td, i) {
          if (heads[i]) { td.setAttribute("data-label", heads[i]); }
          if (!td.textContent.trim()) { td.classList.add("pl-empty"); }
        });
      });
    });
  }

  // On paper there is nothing to tap, so every detail is open.
  var opened = [];
  window.addEventListener("beforeprint", function () { opened = Array.prototype.slice.call(document.querySelectorAll("details:not([open])")); opened.forEach(function (d) { d.open = true; }); });
  window.addEventListener("afterprint", function () { opened.forEach(function (d) { d.open = false; }); });
  $("#pl-print").addEventListener("click", function () { window.print(); });
})();
