// Printable plan for Project Pass holders (ADR-0016). Plain JavaScript.
// Reads /api/designs/<id>/plan and lays it out on two printed pages.
(function () {
  "use strict";
  var $ = function (sel) { return document.querySelector(sel); };
  var m = /^#d=([0-9a-f]{32})$/.exec(window.location.hash);

  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function money(n) { return "$" + Number(n).toLocaleString("en-US"); }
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

  if (!m) { return fail("Open a design first, then choose “Open the printable plan”."); }
  var id = m[1];
  $("#pl-back").href = "/design.html#d=" + id;

  fetch("/api/designs/" + id + "/plan", { credentials: "same-origin" }).then(function (r) {
    return r.json().catch(function () { return {}; }).then(function (body) {
      if (r.status === 401) { window.location.href = "/design.html"; throw new Error("signin"); }
      if (r.status === 402) { fail(body.error, "Get the Project Pass", "/design.html#d=" + id); throw new Error("pass"); }
      if (!r.ok) { fail(body.error || "Something went wrong. Please try again.", "Back to my design", "/design.html#d=" + id); throw new Error("other"); }
      return body;
    });
  }).then(render).catch(function () { /* shown above */ });

  function render(p) {
    track("plan_opened");
    var lab = (p.prefs && p.prefs.labels) || {}, a = p.analysis || {}, e = p.estimate || {}, shop = p.shopping || {}, reb = p.rebate || {};
    document.title = (lab.area || "Yard") + " plan: " + (lab.style || "") + " — YardViz";
    $("#pl-title").textContent = (lab.area || "Yard") + ": " + (lab.style || "");
    $("#pl-meta").textContent = ["About " + Number(p.prefs.sqft).toLocaleString() + " sq ft", "Budget: " + (lab.budget || "—"),
      "Made " + new Date(p.created_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })].join(" · ");
    $("#pl-before").src = p.before_url;
    $("#pl-after").src = p.after_url;
    $("#pl-dl-before").href = p.download_before;
    $("#pl-dl-after").href = p.download_after;
    $("#pl-summary").textContent = a.design_summary || "";
    var zones = $("#pl-zones");
    (a.zones || []).forEach(function (z) {
      var li = el("li"), b = el("strong", z.where.charAt(0).toUpperCase() + z.where.slice(1) + ": ");
      li.appendChild(b); li.appendChild(document.createTextNode(z.design)); zones.appendChild(li);
    });
    (a.materials || []).forEach(function (t) { $("#pl-materials-plan").appendChild(el("li", t)); });
    $("#pl-range").textContent = e.low ? money(e.low) + " – " + money(e.high) : "";
    (p.estimate_parts || []).forEach(function (part) { $("#pl-parts").appendChild(row([part.label, money(part.low) + " – " + money(part.high)])); });
    $("#pl-cost-note").textContent = e.note || "";
    $("#pl-care").textContent = a.care || "";
    if (a.phasing) { $("#pl-phasing").hidden = false; $("#pl-phasing").textContent = "Doing it in phases: " + a.phasing; }

    var water = {};
    (a.plants || []).forEach(function (pl) { water[pl.name] = pl.water; });
    (shop.plants || []).forEach(function (pl) {
      $("#pl-plants").appendChild(row([pl.name, num(pl.quantity), pl.container, num(pl.mature_width_ft) + " ft wide", water[pl.name] || "", pl.where || ""]));
    });
    if (!(shop.plants || []).length) { $("#pl-plants").appendChild(row(["No plants listed for this design.", "", "", "", "", ""])); }
    (shop.materials || []).forEach(function (mt) { $("#pl-mats").appendChild(row([mt.item, num(mt.quantity) + " " + (mt.unit || "")])); });
    $("#pl-mats-table").hidden = !(shop.materials || []).length;
    (shop.tips || []).forEach(function (t) { $("#pl-tips").appendChild(el("li", t)); });

    var box = $("#pl-rebate");
    if (reb.grass_sqft > 0) {
      var t = el("table", null, "pl-table pl-rebate-table"), body = el("tbody");
      body.appendChild(row(["Grass this design replaces (estimate)", "about " + Number(reb.grass_sqft).toLocaleString() + " sq ft"]));
      body.appendChild(row(["Possible City of Sacramento rebate", "up to " + money(reb.estimate) + " ($2.50 per sq ft, $5,000 cap)"]));
      body.appendChild(row(["Plant coverage at maturity (estimate)", "about " + Number(reb.coverage_sqft).toLocaleString() + " sq ft" +
        (reb.coverage_pct !== null && reb.coverage_pct !== undefined ? " (about " + reb.coverage_pct + "% of the grass area)" : "")]));
      t.appendChild(body); box.appendChild(t);
      box.appendChild(el("h3", "Steps, in order"));
      var ol = el("ol", null, "pl-steps");
      ["Check your water bill: only City of Sacramento water customers qualify.",
       "Apply by February 28, 2027 with lawn photos, the plant coverage worksheet and a landscape plan (this plan can help).",
       "Wait for approval and the pre-inspection before removing any grass. Keep the lawn in place and maintained until then.",
       "Do the work within 120 days of approval: water-wise plants and mulch (no artificial turf), and a smart irrigation controller unless you hand-water.",
       "Send receipts and a photo of the finished yard. The rebate is paid against receipts, usually about 12 weeks later."
      ].forEach(function (s) { ol.appendChild(el("li", s)); });
      box.appendChild(ol);
      box.appendChild(el("p", "Questions: City of Sacramento rebate team, 916-808-1337, riverfriendly@cityofsacramento.org.", "pl-fine"));
    } else {
      box.appendChild(el("p", "This design keeps your lawn (or the yard has none), so it doesn't replace grass for the City's rebate. Choose “Replace all of the lawn” or “Replace part of the lawn” for a rebate-ready version."));
    }
    $("#pl-loading").hidden = true;
    $("#pl-actions").hidden = false;
    $("#pl-doc").hidden = false;
  }

  $("#pl-print").addEventListener("click", function () { window.print(); });
})();
