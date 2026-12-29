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

  // A quick count from the last ballpark to the new one: a little motion, not a pretend calculation. v28.9: it used to start at $0.
  var was = null;
  function countTo(el, low, high) {
    var from = was;
    was = [low, high];
    if (reduceMotion || !from) { el.textContent = money(low) + " – " + money(high); return; }
    var start = null, ms = 600;
    function frame(t) {
      if (was[0] !== low || was[1] !== high) { return; }      // a later choice is counting now
      if (start === null) { start = t; }
      var k = Math.min(1, (t - start) / ms), e = 1 - Math.pow(1 - k, 3);
      el.textContent = money(Math.round((from[0] + (low - from[0]) * e) / 100) * 100) + " – " +
        money(Math.round((from[1] + (high - from[1]) * e) / 100) * 100);
      if (k < 1) { requestAnimationFrame(frame); } else { el.textContent = money(low) + " – " + money(high); }
    }
    requestAnimationFrame(frame);
  }

  function chosenBudget() { var b = $("input[name=demo-budget]:checked"); return b ? b.value : "5k_15k"; }

  // Each style has its own picture, area, cost and plants for every budget (ADR-0044).
  function version(s) { return s.budgets[chosenBudget()] || s.budgets["5k_15k"]; }

  // "330 of 470" for a version that leaves part of the yard as it is, otherwise "470".
  function areaText(v) {
    var part = Number(v.sqft || data.sqft), all = Number(data.sqft);
    return (part < all ? part.toLocaleString("en-US") + " of " : "") + all.toLocaleString("en-US");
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
    $("#demo-version").textContent = v.what;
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
        // Sweeps from the old yard to the design and stops where the walk and the seating show.
        slider.set(reduceMotion ? 28 : 88, false);
        if (!reduceMotion) { setTimeout(function () { slider.set(28, true); }, 250); }
      });
    } else {
      showAfter();
    }
    if (!showResult.tracked) { showResult.tracked = true; track("demo_result_viewed");
      Object.keys(data.styles).forEach(function (k) {
        Object.keys(data.styles[k].budgets).forEach(function (b) { new Image().src = "/" + data.styles[k].budgets[b].after; });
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
    Object.keys(d.styles).forEach(function (k) { var i = new Image(); i.src = "/" + d.styles[k].budgets["5k_15k"].after; });
    wire();
    showPhoto();
    track("demo_started");
  }).catch(function () {
    $("#demo-check-head").textContent = "The demo didn't load. Please refresh the page.";
  });
})();
