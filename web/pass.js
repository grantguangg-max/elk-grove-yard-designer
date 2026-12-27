// After Stripe checkout. Sends Stripe's session id to the API, which asks Stripe
// itself whether it's paid and, if so, turns the pass on (ADR-0012). This page
// can't turn a pass on by itself.
(function () {
  "use strict";
  var sessionId = new URLSearchParams(window.location.search).get("session_id") || "";

  function show(id) {
    ["pass-checking", "pass-pending", "pass-active", "pass-signin"].forEach(function (name) {
      document.getElementById(name).hidden = name !== id;
    });
  }

  function getJson(path, init) {
    return fetch(path, init || { credentials: "same-origin" }).then(function (response) {
      if (response.status === 401) { throw new Error("signin"); }
      return response.ok ? response.json() : null;
    });
  }

  function showFromMe() {
    return getJson("/api/me").then(function (me) {
      var pass = me && me.pass;
      if (pass && pass.active_until) {
        document.getElementById("pass-until").textContent = pass.active_until_label;
        document.getElementById("pass-per-day").textContent = pass.designs_per_day;
        if (pass.designs_left === null || pass.designs_left === undefined) {
          // A Pass bought before the 60-design total (v24.3) keeps its daily allowance with no total.
          document.getElementById("pass-allowance").innerHTML = "You can create up to <span id=\"pass-per-day\"></span> " +
            "designs a day until <strong id=\"pass-until\"></strong>.";
          document.getElementById("pass-until").textContent = pass.active_until_label;
          document.getElementById("pass-per-day").textContent = pass.designs_per_day;
        } else {
          document.getElementById("pass-total").textContent = pass.designs_left;
        }
        show("pass-active");
      } else {
        show("pass-pending");
      }
    });
  }

  var confirm = /^cs_(test|live)_[A-Za-z0-9]+$/.test(sessionId)
    ? getJson("/api/pass/confirm", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    })
    : Promise.resolve(null);

  confirm.then(showFromMe).catch(function (err) {
    show(err && err.message === "signin" ? "pass-signin" : "pass-pending");
  });
}());
