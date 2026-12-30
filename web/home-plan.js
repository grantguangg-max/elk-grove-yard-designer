// Whole-home plan for Project Pass holders (ADR-0021). Plain JavaScript.
// Reads /api/home/plan: every area's picked views, costed by view, area and home,
// one shopping list, the lawn rebate counted once, and one quote request.
(function () {
  "use strict";
  // From the City's terms, checked December 26, 2026 (ADR-0033).
  var ELIGIBLE_COSTS = "The City pays back planting, weed barrier, mulch and irrigation materials, plus at most $800 of labor by a licensed C-27 landscaper. Boulders, border materials, soil amendments, seeds and tools aren't covered. Funds are limited, first come, first served.";
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var tries = 0;

  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function money(n) { return "$" + Number(n).toLocaleString("en-US"); }
  function range(lo, hi) { return money(lo) + " – " + money(hi); }
  // "1 cubic yard", not "1 cubic yards".
  function unit(m) { var u = String(m.unit || ""); return Number(m.quantity) !== 1 ? u : u.replace(/\b(yard|ton|roll|bag|kit|piece|pallet)s\b/i, "$1").replace(/\bfeet\b/i, "foot"); }
  function num(n) { var v = Number(n); return Math.round(v) === v ? String(v) : v.toFixed(1); }
  function row(cells, cls) {
    var tr = el("tr", null, cls);
    cells.forEach(function (c) { var td = el("td"); if (c instanceof Node) { td.appendChild(c); } else { td.textContent = c; } tr.appendChild(td); });
    return tr;
  }
  function head(cells) {
    var tr = el("tr");
    cells.forEach(function (c) { tr.appendChild(el("th", c)); });
    var thead = el("thead");
    thead.appendChild(tr);
    return thead;
  }
  function viewName(area, v, i) { return v.label || (i === 0 ? "First view" : "View " + (i + 1)); }
  function setStatus(node, text, kind) { node.textContent = text || ""; node.className = "form-status" + (kind ? " " + kind : ""); }
  function fail(text, button, href) {
    $("#pl-loading").hidden = true;
    $("#pl-locked").hidden = false;
    $("#pl-locked-text").textContent = text;
    if (button) { $("#pl-locked-btn").textContent = button; }
    if (href) { $("#pl-locked-btn").href = href; }
  }

  function load() {
    fetch("/api/home/plan", { credentials: "same-origin" }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (r.status === 401) { window.location.href = "/design.html"; throw new Error("signin"); }
        if (r.status === 402) { fail(body.error, "Get the Project Pass", "/design.html#pass"); throw new Error("pass"); }
        if (!r.ok) { fail(body.error || "Something went wrong. Please try again.", "Back to my designs", "/design.html"); throw new Error("other"); }
        return body;
      });
    }).then(render).catch(function () { /* shown above */ });
  }

  function render(p) {
    var t = p.total || {};
    document.title = "Whole-home plan | YardViz";
    $("#hp-title").textContent = p.name || "My home";
    $("#hp-meta").textContent = [t.areas + (t.areas === 1 ? " area" : " areas"), t.views + (t.views === 1 ? " view" : " views"),
      "about " + Number(t.sqft || 0).toLocaleString() + " sq ft",
      "Made " + new Date(p.made_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })].join(" · ");
    $("#hp-range").textContent = range(t.low, t.high);

    var costs = $("#hp-area-costs"), thumbs = $("#hp-thumbs"), areasBox = $("#hp-areas");
    costs.textContent = ""; thumbs.textContent = ""; areasBox.textContent = "";
    (p.areas || []).forEach(function (a) {
      var many = a.views.length > 1;
      costs.appendChild(row([a.label + (many ? " (" + a.views.length + " views)" : ""), range(a.low, a.high)]));
      a.views.forEach(function (v, i) {
        var li = el("li"), img = el("img");
        img.src = v.after_url || ""; img.alt = "Design for " + a.label;
        li.appendChild(img);
        li.appendChild(el("span", "★ " + a.label + (many ? " · " + viewName(a, v, i) : "")));
        thumbs.appendChild(li);
      });
      areasBox.appendChild(areaSection(a));
    });
    costs.appendChild(row(["Whole home", range(t.low, t.high)], "hp-total"));
    $("#hp-not-started").hidden = !(p.not_started || []).length;
    $("#hp-not-started").textContent = "Not designed yet: " + (p.not_started || []).join(", ") + ".";

    renderShopping(p);
    renderRebate(p.rebate || {});
    renderQuote(p);

    var pending = p.pending || [];
    $("#hp-pending").hidden = !pending.length;
    $("#hp-pending").textContent = pending.length ? "Still writing the shopping list for " + pending.join(", ") +
      ". This page updates in a few seconds." : "";
    if (pending.length && tries < 6) { tries += 1; setTimeout(load, 4000); }

    $("#pl-loading").hidden = true;
    $("#pl-actions").hidden = false;
    $("#pl-doc").hidden = false;
    cardify();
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

  function areaSection(a) {
    var many = a.views.length > 1;
    var sec = el("section", null, "pl-page pl-break hp-area" + (many ? " hp-many" : ""));
    sec.appendChild(el("p", "Area", "pl-brand"));
    sec.appendChild(el("h2", a.label, "pl-h2-big"));
    var bits = [many ? a.views.length + " views · designed as one garden" : (a.views[0].style || ""),
                "about " + Number(a.sqft).toLocaleString() + " sq ft" + (a.views.some(function (v) { return v.measured_sqft; }) ? " in the photo" + (many ? "s" : "") : "")];
    if ((a.connects_to || []).length) { bits.push("meets your " + a.connects_to.join(" and ").toLowerCase()); }
    sec.appendChild(el("p", bits.filter(Boolean).join(" · "), "pl-meta"));

    a.views.forEach(function (v, i) {
      var box = el("div", null, "hp-view");
      if (many) { box.appendChild(el("h3", "★ " + viewName(a, v, i) + " · " + range(v.low, v.high))); }
      var pair = el("div", null, "pl-images");
      [["Before", v.before_url, "The " + a.label.toLowerCase() + " before"], ["Design concept", v.after_url, "YardViz design concept"]]
        .forEach(function (x) {
          var fig = el("figure"), img = el("img");
          img.src = x[1] || ""; img.alt = x[2];
          fig.appendChild(img); fig.appendChild(el("figcaption", x[0]));
          pair.appendChild(fig);
        });
      box.appendChild(pair);
      if (v.summary) { box.appendChild(el("p", v.summary, "pl-summary")); }
      sec.appendChild(box);
    });

    var two = el("div", null, "pl-two");
    var left = el("div"), right = el("div");
    left.appendChild(el("h2", a.label + " plants"));
    var table = el("table", null, "pl-table hp-by-view");
    table.appendChild(head(["Plant"].concat(many ? a.views.map(function (v, i) { return viewName(a, v, i); }) : []).concat([many ? "Total" : "Qty"])));
    var tb = el("tbody");
    (a.plants || []).forEach(function (pl) {
      var cells = [pl.name];
      if (many) { a.views.forEach(function (v) { cells.push(pl.by_view[v.id] ? String(pl.by_view[v.id]) : "–"); }); }
      cells.push(String(pl.total));
      tb.appendChild(row(cells));
    });
    if (!(a.plants || []).length) { tb.appendChild(row(["Plant list coming…"].concat(many ? a.views.map(function () { return ""; }) : []).concat([""]))); }
    table.appendChild(tb);
    left.appendChild(table);
    if (many) {
      var shared = (a.plants || []).filter(function (pl) { return a.views.every(function (v) { return pl.by_view[v.id]; }); })
        .map(function (pl) { return pl.name; });
      if (shared.length) { left.appendChild(el("p", "Repeated in every view, so they read as one garden: " + shared.join(", ") + ".", "pl-fine")); }
    }
    right.appendChild(el("h2", a.label + " cost"));
    var ct = el("table", null, "pl-table pl-parts"), cb = el("tbody");
    a.views.forEach(function (v, i) { cb.appendChild(row([many ? viewName(a, v, i) : (v.style || a.label), range(v.low, v.high)])); });
    if (many) { cb.appendChild(row([a.label, range(a.low, a.high)], "hp-total")); }
    ct.appendChild(cb);
    right.appendChild(ct);
    a.views.forEach(function (v, i) {        // ADR-0076
      if (v.measured_sqft) {
        right.appendChild(el("p", (many ? viewName(a, v, i) + ": updated" : "Updated") + " using your measurements, " + Number(v.measured_sqft).toLocaleString("en-US") +
          " sq ft of beds." + (v.photo_low ? " From the photo alone it was " + range(v.photo_low, v.photo_high) + "." : ""), "pl-fine"));
      }
    });
    if (many) {
      right.appendChild(el("p", "Each view's size comes from its own photo. Photos that overlap may count a strip twice, " +
        "so check the total square feet (about " + Number(a.sqft).toLocaleString() + " here) before you get quotes.", "pl-fine"));
    }
    var mats = [];
    a.views.forEach(function (v) { (v.materials || []).forEach(function (m) { if (mats.indexOf(m) < 0) { mats.push(m); } }); });
    if (mats.length) {
      right.appendChild(el("h2", "Materials"));
      var ul = el("ul", null, "hp-mats-list");
      mats.slice(0, 6).forEach(function (m) { ul.appendChild(el("li", m)); });
      right.appendChild(ul);
    }
    two.appendChild(left); two.appendChild(right);
    sec.appendChild(two);
    return sec;
  }

  function renderShopping(p) {
    var body = $("#hp-plants");
    body.textContent = "";
    (p.shopping || []).forEach(function (pl) {
      var nm = el("span");
      nm.appendChild(document.createTextNode(pl.name));
      if (pl.botanical_name) { nm.appendChild(el("span", pl.botanical_name, "pl-bot")); }
      body.appendChild(row([nm, num(pl.quantity), pl.container || "", pl.water || "", (pl.where || []).join(", ")]));
    });
    if (!(p.shopping || []).length) { body.appendChild(row(["The shopping list is still being written.", "", "", "", ""])); }
    var mats = $("#hp-mats");
    mats.textContent = "";
    (p.materials || []).forEach(function (m) { mats.appendChild(row([m.item, num(m.quantity) + " " + unit(m), (m.where || []).join(", ")])); });
    $("#hp-mats-table").hidden = !(p.materials || []).length;
  }

  function renderRebate(reb) {
    var box = $("#hp-rebate");
    box.textContent = "";
    if (!(reb.grass_sqft > 0)) {
      box.appendChild(el("p", "None of your picked designs replaces lawn, so there's no grass conversion rebate to claim. " +
        "Choose “Replace all of the lawn” or “Replace part of the lawn” for a rebate-ready version of an area."));
      return;
    }
    var t = el("table", null, "pl-table pl-rebate-table"), b = el("tbody");
    b.appendChild(row(["Grass your picked designs replace (estimate)", "about " + Number(reb.grass_sqft).toLocaleString() + " sq ft"]));
    b.appendChild(row(["Possible City of Sacramento rebate for the property", "up to " + money(reb.estimate) +
      " of eligible costs ($" + Number(reb.rate).toFixed(2) + " per sq ft, " + money(reb.cap) + " cap)"]));
    t.appendChild(b);
    box.appendChild(t);
    if (reb.capped) {
      box.appendChild(el("p", "Your areas add up to more than the cap. The cap is per single-family property, so it's counted once " +
        "for the whole home, not once per area.", "pl-fine"));
    }
    if ((reb.areas || []).length) {
      box.appendChild(el("h3", "Plant coverage by area"));
      var at = el("table", null, "pl-table hp-coverage"), ab = el("tbody");
      at.appendChild(head(["Area", "Grass replaced", "Coverage at maturity", "Eligible plants"]));
      reb.areas.forEach(function (a) {
        ab.appendChild(row([a.label, Number(a.grass_sqft).toLocaleString() + " sq ft",
          a.coverage_pct + "% (City minimum " + reb.coverage_target + "%)", String(a.plants)]));
      });
      at.appendChild(ab);
      box.appendChild(at);
      box.appendChild(el("p", "The City judges each converted area on its own, so each needs its own coverage. Each design's own " +
        "plan has the full coverage worksheet for the application.", "pl-fine"));
    }
    if ((reb.checks || []).length) {
      box.appendChild(el("h3", "The City's project rules: how your plan measures up"));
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
    box.appendChild(el("h3", "Steps, in order"));
    var ol = el("ol", null, "pl-steps");
    ["Check your water bill: only City of Sacramento water customers qualify.",
     "Apply by February 28, 2027 with lawn photos, a plant coverage worksheet for each area and the City's landscape plan sketch. The sketch needs measurements, the place of every plant and a legend. For a front yard you've measured, that design's own plan has a draft. Draw the other areas with this plan as a guide.",
     "Wait for approval and the pre-inspection before removing any grass.",
     "Do the work within 120 days of approval: water-wise plants and mulch (no artificial turf), and a smart irrigation controller unless you hand-water. Phasing areas? Apply for the ones you'll finish in that window.",
     "Send itemized receipts and a photo, then book the final inspection. The rebate check usually comes within about 12 weeks of it."
    ].forEach(function (s) { ol.appendChild(el("li", s)); });
    box.appendChild(ol);
    box.appendChild(el("p", ELIGIBLE_COSTS, "pl-fine"));
    box.appendChild(el("p", "Questions: City of Sacramento rebate team, 916-808-1337, riverfriendly@cityofsacramento.org.", "pl-fine"));
  }

  // ---------- one quote request for the whole home ----------
  function renderQuote(p) {
    var card = $("#hp-quote");
    card.hidden = false;
    var recent = p.quote_at && (Date.now() / 1000 - p.quote_at) < 30 * 86400;
    $("#hp-quote-done").hidden = !recent;
    $("#quote-form").hidden = !!recent;
    $("#hp-quote-intro").hidden = !!recent;
    $("#hp-quote-jump").hidden = !!recent;
    if (recent) {
      $("#hp-quote-done-text").textContent = "You asked for whole-home quotes on " +
        new Date(p.quote_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric" }) +
        ". Landscapers contact you directly. You can still ask for quotes on a single design from its page.";
    }
  }

  var joined = false;
  function loadPartners() {
    fetch("/api/partners", { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (result) {
      var box = $("#partner-list"), partners = result.partners || [];
      box.textContent = "";
      var match = $("#quote-form").elements.matchMe;
      if (!partners.length) {
        match.checked = true;
        $("#match-label").hidden = true;
        return;  // the page already says we're still signing them up (v28.5)
      }
      $("#hp-quote-intro").textContent = "Free and no obligation: one request to up to three licensed landscapers, with the photo and picked design for each area (up to six views).";
      joined = true;    // v28.9: the page's own words are for the waitlist
      $("#hp-quote-jump").textContent = $("#hp-quote-title").textContent = "Get quotes for the whole home";
      $("#hp-quote-submit").textContent = "Request quotes for the whole home";
      var title = el("p");
      title.appendChild(el("strong", "Pick up to three landscapers"));
      box.appendChild(title);
      partners.forEach(function (partner) {
        var label = el("label", null, "partner"), input = el("input");
        input.type = "checkbox"; input.name = "partner"; input.value = partner.id;
        label.appendChild(input);
        label.appendChild(el("span", partner.name + (partner.cities ? " · " + partner.cities : "") + (partner.license ? " · CSLB #" + partner.license : "")));
        box.appendChild(label);
      });
    }).catch(function () { /* partners are optional */ });
  }

  function wireQuote() {
    var form = $("#quote-form");
    form.addEventListener("change", function (event) {
      if (event.target.name === "partner" && $$("input[name=partner]:checked", form).length > 3) {
        event.target.checked = false;
        setStatus($(".form-status", form), "You can pick up to three.", "error");
      }
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var statusEl = $(".form-status", form), f = form.elements;
      var body = {
        name: f.name.value.trim(), phone: f.phone.value.trim(), zip: f.zip.value.trim(),
        timeline: f.timeline.value, notes: f.notes.value.trim(),
        partnerIds: $$("input[name=partner]:checked", form).map(function (c) { return c.value; }),
        matchMe: f.matchMe.checked, consent: f.consent.checked
      };
      if (!body.name) { return setStatus(statusEl, "Please enter your name.", "error"); }
      if (!/^\d{5}$/.test(body.zip)) { return setStatus(statusEl, "Please enter a 5-digit ZIP code.", "error"); }
      if (!body.timeline) { f.timeline.focus(); return setStatus(statusEl, "Please choose when you'd like to start.", "error"); }
      if (!body.partnerIds.length && !body.matchMe) { return setStatus(statusEl, "Pick a landscaper, or ask us to match you.", "error"); }
      if (!body.consent) { return setStatus(statusEl, "Please agree to share your request with the landscapers.", "error"); }
      var button = $("button[type=submit]", form);
      button.disabled = true;
      setStatus(statusEl, "Sending…");
      fetch("/api/home/quote", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                                 body: JSON.stringify(body) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { if (!r.ok) { throw new Error(b.error || "Something went wrong. Please try again."); } return b; }); })
        .then(function (r) {
          form.hidden = true;
          $("#hp-quote-intro").hidden = true;
          $("#hp-quote-jump").hidden = true;
          $("#hp-quote-done").hidden = false;
          $("#hp-quote-done-text").textContent = (joined ? "Your quote request was sent" : "You're on the waitlist") +
            (r.of > r.views ? " with your first " + r.views + " of " + r.of + " views" : "") + ". Check your email for a confirmation.";
        })
        .catch(function (err) { setStatus(statusEl, err.message, "error"); })
        .then(function () { button.disabled = false; });
    });
  }

  $("#pl-print").addEventListener("click", function () { window.print(); });
  wireQuote();
  loadPartners();
  load();
})();
