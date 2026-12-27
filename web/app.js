// Shared by every page: the sign-in form and the sign-in link result page.
// No libraries, no tracking.
(function () {
  "use strict";

  document.querySelectorAll("form.signin-form").forEach(function (form) {
    var status = form.querySelector(".form-status");
    var button = form.querySelector("button");
    var show = function (text, kind) {
      status.textContent = text;
      status.className = "form-status " + (kind || "");
    };

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var payload = {
        email: form.elements.email.value.trim(),
        agree: form.elements.agree.checked,
        updates: form.elements.updates ? form.elements.updates.checked : false,
        website: form.elements.website ? form.elements.website.value : ""
      };
      // Signing in to buy: the emailed link goes on to checkout (ADR-0012).
      if (form.getAttribute("data-next")) { payload.next = form.getAttribute("data-next"); }
      if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(payload.email)) {
        return show("Please enter a valid email address.", "error");
      }
      if (!payload.agree) {
        return show("Please agree to the Terms of Use and Privacy Policy.", "error");
      }
      button.disabled = true;
      show("Sending…");
      fetch("/api/auth/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      })
        .then(function (response) {
          return response.json().catch(function () { return {}; }).then(function (body) {
            if (response.ok) {
              show(body.message || "Check your inbox for a sign-in link.", "ok");
              form.reset();
            } else if (response.status === 429) {
              show("Lots of requests right now. Please try again in a minute.", "error");
            } else {
              show(body.error || "Something went wrong. Please try again.", "error");
            }
          });
        })
        .catch(function () {
          show("Couldn't reach the server. Check your connection and try again.", "error");
        })
        .then(function () { button.disabled = false; });
    });
  });

  // The Project Pass is offered first as help with the City of Sacramento lawn rebate until its
  // deadline (ADR-0033). The page holds both wordings; the general one shows without JavaScript.
  var rebateOpen = Date.now() < Date.UTC(2027, 2, 1, 8);  // end of Feb 28, 2027 in Pacific time
  document.querySelectorAll("[data-rebate-season]").forEach(function (el) {
    el.hidden = (el.getAttribute("data-rebate-season") === "on") !== rebateOpen;
  });

  // verified.html: show the message that matches ?status=expired|invalid
  var messages = document.querySelectorAll("[data-status]");
  if (messages.length) {
    var current = new URLSearchParams(window.location.search).get("status") || "invalid";
    var matched = false;
    messages.forEach(function (el) {
      var match = el.getAttribute("data-status") === current;
      el.hidden = !match;
      matched = matched || match;
    });
    if (!matched) {
      document.querySelector('[data-status="invalid"]').hidden = false;
    }
  }
})();
