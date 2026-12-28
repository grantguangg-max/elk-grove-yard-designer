// The interactive demo (ADR-0027): the sample yard from photo to plan with no model
// calls. Everything comes from /examples/demo.json (scripts/make_demo.py); the only
// requests are the images and three fire-and-forget funnel counts.
(function () {
  "use strict";
  var $ = function (sel) { return document.querySelector(sel); };
  var $$ = function (sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); };
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // The same ceilings and rule as the site's estimate (estimate.budget_fit).
  var BUDGETS = { under_5k: ["Under $5,000", 5000], "5k_15k": ["$5,000-$15,000", 15000], "15k_30k": ["$15,000-$30,000", 30000],
                  over_30k: ["$30,000+", null] };
  var data = null, slider = null, current = "california_native", shown = false;

  function track(name) {
    try {
      fetch("/api/event", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name }), keepalive: true }).catch(function () {});
    } catch (e) { /* ignore */ }
  }
  function money(n) { return "$" + Math.round(n).toLocaleString("en-US"); }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, reduceMotion ? 0 : ms); }); }

  function rail(step) {
    var order = ["photo", "choices", "result"], at = order.indexOf(step);
    $$(".demo-rail li").forEach(function (li) {
      var i = order.indexOf(li.getAttribute("data-rail"));
      li.classList.toggle("is-current", i === at);
      li.classList.toggle("is-done", i < at);
    });
  }

  function budgetLine(low, high, key) {
    var b = BUDGETS[key], max = b[1], yours = "your budget (" + b[0].replace(/^Under /, "under ") + ")";
    if (max === null || high <= max) { return { text: "Fits " + yours + ".", cls: "" }; }
    if (low < max) {
      return { text: "Only " + money(low) + " – " + money(max) + " of this range fits " + yours +
        ". The high end is about " + money(high - max) + " over, so the plan would start with a first phase.", cls: "near" };
    }
    if (low === max) { return { text: "Only the lowest estimate fits " + yours + ".", cls: "over" }; }
    return { text: "Over " + yours + " by at least " + money(low - max) + ".", cls: "over" };
  }

  // A quick count up to the ballpark: a little motion, not a pretend calculation.
  function countTo(el, low, high) {
    if (reduceMotion) { el.textContent = money(low) + " – " + money(high); return; }
    var start = null, ms = 600;
    function frame(t) {
      if (start === null) { start = t; }
      var k = Math.min(1, (t - start) / ms), e = 1 - Math.pow(1 - k, 3);
      el.textContent = money(Math.round(low * e / 100) * 100) + " – " + money(Math.round(high * e / 100) * 100);
      if (k < 1) { requestAnimationFrame(frame); } else { el.textContent = money(low) + " – " + money(high); }
    }
    requestAnimationFrame(frame);
  }

  function chosenBudget() { var b = $("input[name=demo-budget]:checked"); return b ? b.value : "5k_15k"; }

  // "Under $5k" has its own picture, plan and cost: a smaller first phase (ADR-0040). From $15,000 up, a style with a bigger
  // version shows that one (ADR-0041). Everything else is the $5,000-$15,000 design (ADR-0042).
  function version(s) {
    var b = chosenBudget();
    return (b === "under_5k" ? s.light : b === "15k_30k" || b === "over_30k" ? s.big : null) || s;
  }

  // "230 of 550" for a version that covers part of the yard, otherwise "550".
  function areaText(v) {
    var part = Number(v.sqft || data.sqft), all = Number(data.sqft);
    return (part < all ? part.toLocaleString("en-US") + " of " : "") + all.toLocaleString("en-US");
  }

  function versionLine(s, v) {
    if (v === s.light) {
      return "First phase: about " + areaText(v) + " sq ft. New plants go in the strip by the curb and the front of the bed. " +
        "The tall shrubs and the ground behind them stay as they are. A new walk to the front door isn't included at this budget.";
    }
    var about = "about " + areaText(v) + " sq ft.";
    var text = v === s.big ? v.what + ", " + about : "New plants and a simple new walk, " + about +
      " The two shrubs by the porch stay.";
    if (chosenBudget() === "over_30k") { return text + " This yard doesn't need $30,000 or more: that budget suits larger yards."; }
    return v === s.big ? text : text + " Pick another budget to see a smaller or bigger version.";
  }

  // The picture for the latest choice, also when an earlier one finishes loading after it.
  function showAfter() {
    var url = "/" + version(data.styles[current]).after;
    slider.setAfter(url).then(function () { if (url !== "/" + version(data.styles[current]).after) { showAfter(); } }, function () {});
  }

  function render(style, animate) {
    var s = data.styles[style];
    if (!s) { return; }
    current = style;
    $("#demo-style-name").textContent = s.label;
    $$("#demo-switch button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-style") === style)); });
    $$("input[name=demo-style]").forEach(function (r) { r.checked = r.value === style; });
    var v = version(s);
    if (animate) { countTo($("#demo-range"), v.estimate.low, v.estimate.high); }
    else { $("#demo-range").textContent = money(v.estimate.low) + " – " + money(v.estimate.high); }
    $("#demo-sqft").textContent = areaText(v);
    $("#demo-version").textContent = versionLine(s, v);
    var line = budgetLine(v.estimate.low, v.estimate.high, chosenBudget());
    $("#demo-budget-line").textContent = line.text;
    $("#demo-budget-line").className = "budget-line" + (line.cls ? " " + line.cls : "");
    $("#demo-summary").textContent = v.summary;
    var list = $("#demo-plants");
    list.innerHTML = "";
    v.plants.forEach(function (p) {
      var li = document.createElement("li");
      var name = document.createElement("strong"); name.textContent = p.name;
      var water = document.createElement("span"); water.className = "demo-water"; water.textContent = p.water + " water";
      var why = document.createElement("span"); why.className = "demo-why"; why.textContent = p.why;
      li.appendChild(name); li.appendChild(water); li.appendChild(why);
      list.appendChild(li);
    });
    // "Design my yard free" starts the real form with this style.
    $$("a[data-own]").forEach(function (a) { a.href = "/design.html?style=" + style; });
    if (slider && shown) { showAfter(); }
  }

  function showPhoto() {
    $("#demo-photo-img").src = "/" + data.before;
    var list = $("#demo-check");
    var lines = data.check.slice();
    var chain = wait(350);
    lines.forEach(function (text) {
      chain = chain.then(function () {
        var li = document.createElement("li");
        li.textContent = text;
        list.appendChild(li);
        return wait(320);
      });
    });
    chain.then(function () {
      $("#demo-check-head").textContent = "Your photo looks great.";
      $("#demo-to-choices").disabled = false;
    });
  }

  function showChoices() {
    $("#demo-choices").hidden = false;
    rail("choices");
    $("#demo-choices").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }

  function showResult() {
    var style = ($("input[name=demo-style]:checked") || {}).value || current;
    var s = data.styles[style];
    $("#demo-result").hidden = false;
    rail("result");
    render(style, true);
    var root = $("#demo-compare");
    if (data.focus) { root.style.setProperty("--focus", data.focus); }
    if (!slider) {
      slider = window.YVCompare.init(root);
      slider.show("/" + data.before, "/" + version(s).after).then(function () {
        shown = true;
        showAfter();
        slider.set(12, false);
        if (!reduceMotion) { setTimeout(function () { slider.set(62, true); }, 250); }
      });
    } else {
      showAfter();
    }
    if (!showResult.tracked) { showResult.tracked = true; track("demo_result_viewed");
      Object.keys(data.styles).forEach(function (k) {
        [data.styles[k].light, data.styles[k].big].forEach(function (v) { if (v) { new Image().src = "/" + v.after; } });
      });
    }
    $("#demo-result").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  }

  function wire() {
    $("#demo-to-choices").addEventListener("click", showChoices);
    $("#demo-show").addEventListener("click", showResult);
    $$("#demo-switch button").forEach(function (b) {
      b.addEventListener("click", function () { render(b.getAttribute("data-style"), true); });
    });
    $$("input[name=demo-budget]").forEach(function (r) {
      r.addEventListener("change", function () { if (!$("#demo-result").hidden) { render(current, true); } });
    });
    $$("input[name=demo-style]").forEach(function (r) {
      r.addEventListener("change", function () { if (!$("#demo-result").hidden) { render(r.value, true); } });
    });
    $$("a[data-own]").forEach(function (a) { a.addEventListener("click", function () { track("demo_to_design"); }); });
  }

  fetch("/examples/demo.json", { cache: "no-cache" }).then(function (r) { return r.json(); }).then(function (d) {
    data = d;
    $("#demo-sqft").textContent = Number(d.sqft).toLocaleString("en-US");
    var m = /[?&]style=([a-z_]+)/.exec(window.location.search);
    if (m && d.styles[m[1]]) { current = m[1]; }
    $$("input[name=demo-style]").forEach(function (r) { r.checked = r.value === current; });
    // Warm the cache for the full designs while the photo check plays; the small ones wait until a design is on the page.
    Object.keys(d.styles).forEach(function (k) { var i = new Image(); i.src = "/" + d.styles[k].after; });
    wire();
    showPhoto();
    track("demo_started");
  }).catch(function () {
    $("#demo-check-head").textContent = "The demo didn't load. Please refresh the page.";
  });
})();
