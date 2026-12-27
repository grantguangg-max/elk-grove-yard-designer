// Home page: the before/after showcase and its style buttons.
// Uses real examples from web/examples/examples.json when they exist
// (scripts/try_designs.py --save-example), otherwise the drawn illustrations.
(function () {
  "use strict";

  var root = document.getElementById("home-compare");
  if (!root || !window.YVCompare) return;
  var slider = window.YVCompare.init(root);
  var buttons = Array.prototype.slice.call(document.querySelectorAll(".style-switch button"));
  // Water, upkeep, and what the style is best at, shown on the slider.
  var facts = {
    california_native: ["Very low water", "Low upkeep", "Spring blooms"],
    modern_low_maintenance: ["Low water", "Very low upkeep", "Looks good all year"],
    pollinator_cottage: ["Low water", "Some seasonal pruning", "Blooms spring to fall"],
    family_lawn_lite: ["Moderate water", "Moderate upkeep", "Room to play"]
  };
  var images = {
    before: "/examples/illustration-before.svg",
    after: {
      california_native: "/examples/illustration-after-california_native.svg",
      modern_low_maintenance: "/examples/illustration-after-modern_low_maintenance.svg",
      pollinator_cottage: "/examples/illustration-after-pollinator_cottage.svg",
      family_lawn_lite: "/examples/illustration-after-family_lawn_lite.svg"
    }
  };
  var current = "california_native";
  var NAMES = {
    california_native: "California native", modern_low_maintenance: "Modern low-maintenance",
    pollinator_cottage: "Pollinator cottage", family_lawn_lite: "Family lawn-lite"
  };

  // v24: a style picked here is the style the design form starts with.
  function carryStyle(style) {
    document.querySelectorAll("a[data-cta]").forEach(function (a) {
      a.href = (a.getAttribute("data-cta") === "sample" ? "/demo.html" : "/design.html") + "?style=" + style;
    });
    var start = document.getElementById("showcase-start");
    if (start) {
      document.getElementById("showcase-style").textContent = NAMES[style] || "this style";
      start.hidden = false;
    }
  }

  function pick(style, first) {
    current = style;
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-style") === style)); });
    document.getElementById("fact-water").textContent = facts[style][0];
    document.getElementById("fact-upkeep").textContent = facts[style][1];
    document.getElementById("fact-season").textContent = facts[style][2];
    if (!first) slider.setAfter(images.after[style]);
    // Warm the cache for the others so switching is instant.
    Object.keys(images.after).forEach(function (key) {
      if (key !== style) { var i = new Image(); i.src = images.after[key]; }
    });
  }

  function start() {
    slider.show(images.before, images.after[current]).then(function () {
      pick(current, true);
      if ("IntersectionObserver" in window) {
        var seen = new IntersectionObserver(function (entries) {
          if (entries[0].isIntersecting) { slider.hint(); seen.disconnect(); }
        }, { threshold: 0.6 });
        seen.observe(root);
      }
    });
  }

  buttons.forEach(function (b) {
    b.addEventListener("click", function () { pick(b.getAttribute("data-style"), false); carryStyle(b.getAttribute("data-style")); });
  });

  fetch("/examples/examples.json", { cache: "no-cache" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (real) {
      var usable = real && real.before && real.after &&
        Object.keys(images.after).some(function (key) { return real.after[key]; });
      if (usable) {
        // Real photos: only offer the styles that have one.
        images.before = "/" + real.before;
        Object.keys(images.after).forEach(function (key) {
          if (real.after[key]) images.after[key] = "/" + real.after[key];
          else {
            delete images.after[key];
            buttons.forEach(function (b) { if (b.getAttribute("data-style") === key) b.hidden = true; });
          }
        });
        if (!images.after[current]) current = Object.keys(images.after)[0];
        document.getElementById("showcase-caption").textContent = real.caption ||
          "A real front yard with example YardViz designs in each style. Drag the line, or pick a style.";
        // Which part stays in view when phones crop the slider taller, and
        // where the line starts (both set in examples.json).
        if (real.focus) root.style.setProperty("--focus", real.focus);
        if (real.start) slider.set(Number(real.start), false);
      }
    })
    .catch(function () {})
    .then(start);
})();

// v24.3: count clicks on the home page's design buttons (once a day per visitor, on the server).
(function () {
  "use strict";
  document.querySelectorAll("a[data-cta]").forEach(function (a) {
    a.addEventListener("click", function () {
      try {
        fetch("/api/event", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: "home_cta_clicked" }), keepalive: true }).catch(function () {});
      } catch (e) { /* ignore */ }
    });
  });
})();

// v24: on phones, keep "Design my yard free" one tap away once the hero buttons
// scroll off, and out of the way at the closing call to action.
(function () {
  "use strict";
  var bar = document.getElementById("sticky-cta");
  var hero = document.getElementById("hero-actions");
  var end = document.getElementById("end-cta");
  if (!bar || !hero || !("IntersectionObserver" in window)) return;
  var heroSeen = true, endSeen = false;
  function update() {
    var show = !heroSeen && !endSeen;
    bar.hidden = !show;
    document.body.classList.toggle("sticky-on", show);
  }
  new IntersectionObserver(function (entries) { heroSeen = entries[0].isIntersecting; update(); }).observe(hero);
  if (end) { new IntersectionObserver(function (entries) { endSeen = entries[0].isIntersecting; update(); }).observe(end); }
})();
