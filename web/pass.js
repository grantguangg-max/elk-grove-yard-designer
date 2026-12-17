// After Stripe checkout: show "active" if the API already reports the pass on.
// Nothing here can turn a pass on; only YardViz can (ADR-0012).
(function () {
  "use strict";
  fetch("/api/me", { credentials: "same-origin" }).then(function (response) {
    return response.ok ? response.json() : null;
  }).then(function (me) {
    var pass = me && me.pass;
    if (!pass || !pass.active_until) { return; }
    document.getElementById("pass-until").textContent = pass.active_until_label;
    document.getElementById("pass-per-day").textContent = pass.designs_per_day;
    document.getElementById("pass-pending").hidden = true;
    document.getElementById("pass-active").hidden = false;
  }).catch(function () { /* keep the default message */ });
}());
