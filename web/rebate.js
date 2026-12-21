// Rebate landing page: water-provider checker, rebate calculator, days left.
// Rebate figures are the City of Sacramento grass conversion rebate as of
// December 2026: $2.50 per square foot, up to $5,000 per single-family home,
// for applications submitted by Feb 28, 2027.
(function () {
  "use strict";

  var RATE = 2.5;
  var CAP = 5000;
  var DEADLINE = Date.UTC(2027, 1, 28, 8); // end of Feb 28, 2027 in Pacific time

  // ---------- who sends your water bill ----------
  var options = document.querySelectorAll(".rb-option");
  var answers = document.querySelectorAll("[data-answer]");
  options.forEach(function (button) {
    button.addEventListener("click", function () {
      var pick = button.getAttribute("data-provider");
      options.forEach(function (b) { b.setAttribute("aria-pressed", String(b === button)); });
      answers.forEach(function (a) { a.hidden = a.getAttribute("data-answer") !== pick; });
    });
  });

  // ---------- rebate calculator ----------
  var input = document.getElementById("rb-sqft");
  var amount = document.getElementById("rb-amount");
  var note = document.getElementById("rb-note");
  var cost = document.getElementById("rb-cost");
  var net = document.getElementById("rb-net");
  function money(n) { return "$" + Math.round(n).toLocaleString("en-US"); }
  function update() {
    var sqft = Math.max(0, Math.floor(Number(input.value) || 0));
    var raw = sqft * RATE;
    amount.textContent = money(Math.min(raw, CAP));
    note.textContent = raw > CAP
      ? "Capped at $5,000 for a single-family home."
      : sqft.toLocaleString("en-US") + " sq ft × $2.50 per square foot";
    if (cost && net) {
      var spend = Math.max(0, Number(cost.value) || 0);
      var back = Math.min(raw, CAP, spend);  // paid against receipts: never more than you spend
      net.textContent = money(spend - back);
      if (spend > 0 && spend < Math.min(raw, CAP)) { note.textContent = "Limited to what you spend: the rebate is paid against receipts."; amount.textContent = money(back); }
    }
  }
  if (input) {
    input.addEventListener("input", update);
    if (cost) { cost.addEventListener("input", update); }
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
