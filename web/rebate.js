// Rebate landing page: water-provider checker, rebate calculator, days left.
// Rebate figures are the City of Sacramento grass conversion rebate as of
// December 2026: $2.50 per square foot, up to $5,000 per single-family home,
// for applications submitted by Feb 28, 2027.
(function () {
  "use strict";

  var RATE = 2.5;
  var CAP = 5000;
  var LABOR_CAP = 800;  // the most C-27 labor the City counts (its terms and conditions)
  var DEADLINE = Date.UTC(2027, 2, 1, 8); // end of Feb 28, 2027 in Pacific time (midnight PST, March 1)

  // ---------- who sends your water bill ----------
  var options = document.querySelectorAll(".rb-option");
  var answers = document.querySelectorAll("[data-answer]");
  options.forEach(function (button) {
    button.addEventListener("click", function () {
      var pick = button.getAttribute("data-provider");
      options.forEach(function (b) { b.setAttribute("aria-pressed", String(b === button)); });
      answers.forEach(function (a) { a.hidden = a.getAttribute("data-answer") !== pick; });
      showFigures(pick);
    });
  });

  // v24: the calculator uses the City of Sacramento's rates, so it shows figures only
  // for City customers; other answers explain why there's no number.
  var PICK_TEXT = {
    county: "Sacramento County Water Agency's rebate is paused, so there's no rebate to estimate right now.",
    other: "This calculator uses the City of Sacramento's rebate. Your provider's program has its own amounts and rules: check your water bill or the County's Purveyor Lookup."
  };
  var CLOSED = Date.now() >= DEADLINE;  // v24.1: no stale figures after the City's deadline
  PICK_TEXT.city = "The City's application deadline of February 28, 2027 has passed. Check the City's grass conversion page for a new round.";
  function showFigures(pick) {
    var figures = document.getElementById("rb-figures"), note = document.getElementById("rb-pick");
    if (!figures || !note) { return; }
    var show = pick === "city" && !CLOSED;
    figures.hidden = !show;
    note.hidden = show;
    if (PICK_TEXT[pick]) { note.textContent = PICK_TEXT[pick]; }
    // v24.3: the phone banner follows the answer instead of repeating "up to $5,000".
    var banner = document.getElementById("rb-mobile-text");
    if (banner && showFigures.cityHTML === undefined) { showFigures.cityHTML = banner.innerHTML; }
    if (banner && pick === "city" && !CLOSED) { banner.innerHTML = showFigures.cityHTML; }
    if (banner && pick !== "city") {
      banner.textContent = pick === "county" ? "County rebate paused · design free anyway" : "Check your provider's rebate";
    } else if (banner && CLOSED) {
      banner.textContent = "City rebate deadline passed";
    }
  }
  if (CLOSED) {
    var banner0 = document.getElementById("rb-mobile-text");
    if (banner0) { banner0.textContent = "City rebate deadline passed"; }
  }
  if (CLOSED) {
    var city = document.querySelector('[data-answer="city"]');
    if (city) {
      city.querySelector("h3").textContent = "The City's rebate deadline has passed.";
      var text = city.querySelector("p:not(.rb-kicker)");
      if (text) { text.textContent = "Applications were due February 28, 2027. Check the City's grass conversion page for a new round. A water-wise yard still lowers your water bill and upkeep."; }
      var kicker = city.querySelector(".rb-kicker");
      if (kicker) { kicker.hidden = true; }
      // The Pass stops being offered as rebate help (ADR-0033).
      ["rb-pass", "rb-pass-sample", "rb-pass-fine"].forEach(function (id) {
        var part = document.getElementById(id);
        if (part) { part.hidden = true; }
      });
    }
  }

  // ---------- rebate calculator ----------
  var input = document.getElementById("rb-sqft");
  var amount = document.getElementById("rb-amount");
  var note = document.getElementById("rb-note");
  var materials = document.getElementById("rb-materials");
  var labor = document.getElementById("rb-labor");
  function money(n) { return "$" + Math.floor(n).toLocaleString("en-US"); }
  function dollars(el) { return Math.max(0, Number(el && el.value) || 0); }
  // The smallest of: $2.50 per square foot, $5,000, and the costs the City counts.
  function update() {
    var sqft = Math.max(0, Math.floor(Number(input.value) || 0));
    var byArea = Math.min(sqft * RATE, CAP);
    var eligible = dollars(materials) + Math.min(dollars(labor), LABOR_CAP);
    var bad = [input, materials, labor].some(function (el) { return el && (Number(el.value) < 0 || (el.validity && el.validity.badInput)); });
    if (bad) {
      amount.textContent = "—";
      note.textContent = "Please enter numbers of zero or more.";
      return;
    }
    amount.textContent = "up to " + money(Math.min(byArea, eligible));
    note.textContent = eligible < byArea ? "Limited to the costs the City counts: " + money(eligible) + "."
      : sqft * RATE > CAP ? "Capped at $5,000 for a single-family home."
      : sqft.toLocaleString("en-US") + " sq ft × $2.50 per square foot";
  }
  if (input) {
    [input, materials, labor].forEach(function (el) { if (el) { el.addEventListener("input", update); } });
    update();
  }

  // ---------- days left ----------
  var days = Math.ceil((DEADLINE - Date.now()) / 86400000);
  document.querySelectorAll(".rb-days-left").forEach(function (el) {
    var short = el.classList.contains("rb-days-short");
    var tail = el.closest(".rb-days") ? " · " : "";
    if (days > 1) el.textContent = days + (short ? " days left" : " days left to apply") + tail;
    else if (days === 1) el.textContent = "Last day to apply" + tail;
    else el.textContent = short ? "See the City's rebate" : "";
  });
}());
