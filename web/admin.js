// YardViz admin portal (ADR-0014). Plain JavaScript, no build step.
//
// Sign-in: Cognito managed login (password + authenticator app), OAuth 2.0
// authorization code with PKCE. Tokens live in sessionStorage only (gone when
// the tab closes) and are sent as a Bearer token to /api/admin/*, where API
// Gateway checks them before the admin Lambda runs.
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var KEY = "yv_admin";
  var config = null;
  var state = { range: "7d", funnel: null };
  var current = null; // the homeowner being looked at

  // ---------- helpers ----------
  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "className") { node.className = attrs[k]; } else { node.setAttribute(k, attrs[k]); }
    });
    if (text !== undefined && text !== null) { node.textContent = text; }
    return node;
  }
  function when(ts, withTime) {
    if (!ts) { return "—"; }
    var opts = { timeZone: "America/Los_Angeles", month: "short", day: "numeric", year: "numeric" };
    if (withTime) { opts.hour = "numeric"; opts.minute = "2-digit"; }
    return new Date(Number(ts) * 1000).toLocaleString("en-US", opts);
  }
  function status(sel, text, ok) {
    var node = $(sel);
    node.textContent = text || "";
    node.className = "form-status" + (text ? (ok ? " ok" : " error") : "");
  }
  function b64url(bytes) {
    var s = "";
    bytes.forEach(function (b) { s += String.fromCharCode(b); });
    return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function randomString() { return b64url(crypto.getRandomValues(new Uint8Array(32))); }
  function redirectUri() { return window.location.origin + "/admin.html"; }
  function claims(jwt) {
    try { return JSON.parse(atob(jwt.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))); } catch (e) { return {}; }
  }

  // ---------- tokens ----------
  function saved() {
    try { return JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch (e) { return null; }
  }
  function save(t) { try { sessionStorage.setItem(KEY, JSON.stringify(t)); } catch (e) { /* private mode */ } }
  function forget() { try { sessionStorage.removeItem(KEY); } catch (e) { /* ignore */ } }

  function tokenRequest(params) {
    params.client_id = config.clientId;
    return fetch("https://" + config.loginDomain + "/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams(params).toString()
    }).then(function (r) {
      return r.json().then(function (body) {
        if (!r.ok) { throw new Error(body.error_description || body.error || "Sign-in failed."); }
        return body;
      });
    }).then(function (body) {
      var old = saved() || {};
      var t = {
        access: body.access_token, id: body.id_token || old.id,
        refresh: body.refresh_token || old.refresh,
        expires: Date.now() + (body.expires_in || 3600) * 1000 - 60000
      };
      save(t);
      return t;
    });
  }

  function accessToken() {
    var t = saved();
    if (!t) { return Promise.reject(new Error("signed out")); }
    if (Date.now() < t.expires) { return Promise.resolve(t.access); }
    if (!t.refresh) { return Promise.reject(new Error("signed out")); }
    return tokenRequest({ grant_type: "refresh_token", refresh_token: t.refresh }).then(function (n) { return n.access; });
  }

  function signIn() {
    var verifier = randomString(), state = randomString();
    sessionStorage.setItem(KEY + "_pkce", JSON.stringify({ verifier: verifier, state: state }));
    crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)).then(function (hash) {
      var q = new URLSearchParams({
        response_type: "code", client_id: config.clientId, redirect_uri: redirectUri(),
        scope: "openid email", state: state,
        code_challenge_method: "S256", code_challenge: b64url(new Uint8Array(hash))
      });
      window.location.assign("https://" + config.loginDomain + "/oauth2/authorize?" + q.toString());
    });
  }

  function finishSignIn(params) {
    var pkce = null;
    try { pkce = JSON.parse(sessionStorage.getItem(KEY + "_pkce") || "null"); } catch (e) { pkce = null; }
    sessionStorage.removeItem(KEY + "_pkce");
    history.replaceState(null, "", "/admin.html");
    if (!pkce || pkce.state !== params.get("state")) { return Promise.reject(new Error("Sign-in expired. Please try again.")); }
    return tokenRequest({ grant_type: "authorization_code", code: params.get("code"),
                          redirect_uri: redirectUri(), code_verifier: pkce.verifier });
  }

  function signOut() {
    forget();
    var q = new URLSearchParams({ client_id: config.clientId, logout_uri: redirectUri() });
    window.location.assign("https://" + config.loginDomain + "/logout?" + q.toString());
  }

  function api(path, options) {
    options = options || {};
    return accessToken().then(function (token) {
      var init = { method: options.method || "GET", headers: { Authorization: "Bearer " + token } };
      if (options.body) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(options.body); }
      return fetch(path, init);
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (r.status === 401) { forget(); showSignIn("Your session ended. Please sign in again."); throw new Error("Please sign in again."); }
        if (!r.ok) { throw new Error(body.error || "Something went wrong."); }
        return body;
      });
    }, function (err) {
      if (err.message === "signed out") { showSignIn(); }
      throw err;
    });
  }

  // ---------- views ----------
  function showSignIn(message) {
    $("#adm-loading").hidden = true;
    $("#adm-nav").hidden = true;
    $$(".adm-tabpanel").forEach(function (p) { p.hidden = true; });
    $("#adm-signin").hidden = false;
    $("#adm-signin-error").textContent = message || "";
  }

  function showTab(name) {
    $("#adm-loading").hidden = true;
    $("#adm-signin").hidden = true;
    $("#adm-nav").hidden = false;
    $$("#adm-nav .adm-tab").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.tab === name)); });
    $$(".adm-tabpanel").forEach(function (p) { p.hidden = p.id !== "tab-" + name; });
    if (name === "dashboard") { loadSummary(); }
    if (name === "chats") { loadChats(); }
    if (name === "plants") { loadPlants(); }
  }

  // ---------- dashboard ----------
  var TILES = [
    ["signups", "Sign-ups"], ["designs", "Designs"], ["failed", "Failed designs"],
    ["shares", "Shares"], ["quotes", "Quote requests"], ["passes", "Passes sold"]
  ];

  function loadSummary() {
    $("#adm-updated").textContent = "Loading…";
    api("/api/admin/summary").then(function (s) {
      var tiles = $("#adm-tiles");
      tiles.textContent = "";
      var cap = el("div", { className: "adm-tile adm-tile-hero" });
      cap.appendChild(el("span", { className: "adm-tile-label" }, "Designs used today"));
      cap.appendChild(el("strong", {}, s.today.designs_used + " / " + s.today.designs_cap));
      var bar = el("div", { className: "adm-meter" });
      var fill = el("span", {});
      fill.style.width = Math.min(100, 100 * s.today.designs_used / Math.max(1, s.today.designs_cap)) + "%";
      bar.appendChild(fill);
      cap.appendChild(bar);
      tiles.appendChild(cap);
      TILES.forEach(function (t) {
        var tile = el("div", { className: "adm-tile" });
        tile.appendChild(el("span", { className: "adm-tile-label" }, t[1]));
        tile.appendChild(el("strong", {}, String(s.windows["7d"][t[0]])));
        tile.appendChild(el("span", { className: "adm-tile-sub" }, "today " + s.windows.today[t[0]] + " · 30 days " + s.windows["30d"][t[0]]));
        tiles.appendChild(tile);
      });
      var totals = el("div", { className: "adm-tile" });
      totals.appendChild(el("span", { className: "adm-tile-label" }, "Right now"));
      totals.appendChild(el("strong", {}, String(s.totals.users)));
      totals.appendChild(el("span", { className: "adm-tile-sub" }, "accounts · " + s.totals.active_passes + " active passes · " + s.totals.live_shares + " live shares"));
      tiles.appendChild(totals);

      state.funnel = s.funnel;
      renderFunnel();
      barChart($("#chart-designs"), "Designs per day", s.chart, "designs");
      barChart($("#chart-signups"), "Sign-ups per day", s.chart, "signups");

      var said = $("#adm-answers");
      said.textContent = "";
      (s.answers || []).forEach(function (a) {
        var li = el("li");
        li.appendChild(el("strong", {}, { yes: "Yes", maybe: "Maybe", no: "No" }[a.use] || "—"));
        li.appendChild(document.createTextNode(" · " + (a.missing || "nothing written") + " "));
        li.appendChild(el("span", { className: "hint" }, when(a.at, true) + " · " + (a.area || "") + (a.style ? ": " + a.style : "")));
        said.appendChild(li);
      });
      if (!said.children.length) { said.appendChild(el("li", { className: "hint" }, "No answers yet.")); }

      var body = $("#adm-recent");
      body.textContent = "";
      if (!s.recent.length) {
        var tr0 = el("tr");
        tr0.appendChild(el("td", { colspan: "5", className: "hint" }, "No designs yet."));
        body.appendChild(tr0);
      }
      s.recent.forEach(function (d) {
        var tr = el("tr");
        tr.appendChild(el("td", {}, when(d.created_at, true)));
        var who = el("td");
        if (d.email) {
          var b = el("button", { type: "button", className: "link" }, d.email);
          b.addEventListener("click", function () { lookup(d.email); });
          who.appendChild(b);
        } else { who.textContent = "—"; }
        tr.appendChild(who);
        tr.appendChild(el("td", {}, (d.area || "") + (d.style ? ": " + d.style : "")));
        var st = el("td");
        st.appendChild(statusBadge(d.status));
        if (d.message && d.status === "failed") { st.appendChild(el("div", { className: "hint" }, d.message)); }
        tr.appendChild(st);
        var tags = el("td");
        if (d.shared) { tags.appendChild(el("span", { className: "adm-tag" }, "shared")); }
        if (d.quoted) { tags.appendChild(el("span", { className: "adm-tag" }, "quote")); }
        tr.appendChild(tags);
        body.appendChild(tr);
      });
      $("#adm-updated").textContent = "Updated " + new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
    }).catch(function (err) { $("#adm-updated").textContent = err.message; });
  }

  // Funnel: one bar per step, as wide as its count against the first step's,
  // with the share that carried on from the step before.
  var BROWSER_STEPS = { result_viewed: 1, pass_offer_seen: 1, pass_offer_clicked: 1 };
  function renderFunnel() {
    var f = state.funnel, list = $("#adm-funnel");
    if (!f) { return; }
    var counts = f[state.range] || {};
    var first = Math.max(1, counts[f.steps[0].name] || 0);
    list.textContent = "";
    var prev = null;
    f.steps.forEach(function (step) {
      var n = counts[step.name] || 0;
      var li = el("li");
      var label = el("span", { className: "adm-f-label" }, step.label);
      if (BROWSER_STEPS[step.name]) { label.appendChild(el("span", { className: "adm-tag" }, "page")); }
      li.appendChild(label);
      var track = el("span", { className: "adm-f-track" });
      var bar = el("span", { className: "adm-f-bar" });
      bar.style.width = (n ? Math.min(100, Math.max(2, 100 * n / first)) : 0) + "%";
      track.appendChild(bar);
      li.appendChild(track);
      li.appendChild(el("strong", { className: "adm-f-n" }, String(n)));
      li.appendChild(el("span", { className: "adm-f-pct" }, prev === null ? "" : (prev ? Math.round(100 * n / prev) + "% of previous" : "—")));
      list.appendChild(li);
      prev = n;
    });
    (f.extras || []).forEach(function (x, i) {
      var li = el("li", { className: "adm-f-extra" + (i === 0 ? " first" : "") });
      li.appendChild(el("span", { className: "adm-f-label" }, x.label));
      li.appendChild(el("span", { className: "adm-f-track" }));
      li.appendChild(el("strong", { className: "adm-f-n" }, String(counts[x.name] || 0)));
      li.appendChild(el("span", { className: "adm-f-pct" }, ""));
      list.appendChild(li);
    });
  }

  function statusBadge(state) {
    var cls = state === "done" ? "good" : state === "failed" ? "bad" : "wait";
    var label = state === "done" ? "Done" : state === "failed" ? "Failed" : (state || "—");
    return el("span", { className: "adm-status adm-status-" + cls }, label);
  }

  // One series, one hue: no legend. Hover or focus a bar for its value; the
  // hidden table is the same data for screen readers.
  function barChart(figure, title, rows, field) {
    figure.textContent = "";
    var max = Math.max(1, Math.max.apply(null, rows.map(function (r) { return r[field]; })));
    var total = rows.reduce(function (a, r) { return a + r[field]; }, 0);
    var head = el("figcaption", { className: "adm-chart-head" });
    head.appendChild(el("span", {}, title));
    head.appendChild(el("strong", {}, total + " in 14 days"));
    figure.appendChild(head);
    var plot = el("div", { className: "adm-bars", "aria-hidden": "true" });
    var axisMax = el("span", { className: "adm-axis-max" }, String(max));
    plot.appendChild(axisMax);
    rows.forEach(function (r) {
      var slot = el("div", { className: "adm-bar-slot", tabindex: "0" });
      var barEl = el("span", { className: "adm-bar" + (r[field] ? "" : " adm-bar-zero") });
      barEl.style.height = (r[field] ? Math.max(3, 100 * r[field] / max) : 0) + "%";
      slot.appendChild(barEl);
      var label = new Date(r.day + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
      var show = function () { tip(slot, label + ": " + r[field] + " " + title.split(" per")[0].toLowerCase()); };
      slot.addEventListener("mouseenter", show);
      slot.addEventListener("focus", show);
      slot.addEventListener("mouseleave", hideTip);
      slot.addEventListener("blur", hideTip);
      plot.appendChild(slot);
    });
    figure.appendChild(plot);
    var axis = el("div", { className: "adm-axis", "aria-hidden": "true" });
    axis.appendChild(el("span", {}, shortDay(rows[0].day)));
    axis.appendChild(el("span", {}, "Today"));
    figure.appendChild(axis);
    var table = el("table", { className: "sr-only" });
    table.appendChild(el("caption", {}, title));
    rows.forEach(function (r) {
      var tr = el("tr");
      tr.appendChild(el("th", { scope: "row" }, r.day));
      tr.appendChild(el("td", {}, String(r[field])));
      table.appendChild(tr);
    });
    figure.appendChild(table);
  }
  function shortDay(day) { return new Date(day + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }); }
  function tip(anchor, text) {
    var t = $("#adm-tip"), r = anchor.getBoundingClientRect();
    t.textContent = text;
    t.hidden = false;
    t.style.left = Math.max(8, Math.min(window.innerWidth - t.offsetWidth - 8, r.left + r.width / 2 - t.offsetWidth / 2)) + "px";
    t.style.top = (window.scrollY + r.top - t.offsetHeight - 8) + "px";
  }
  function hideTip() { $("#adm-tip").hidden = true; }

  // ---------- typed-in plants (ADR-0019) ----------
  var LEAF = { E: "evergreen", D: "deciduous", WD: "dies back in winter", SD: "summer-dormant", A: "cool-season annual", AW: "warm-season annual" };
  function loadPlants() {
    var box = $("#adm-plants");
    $("#adm-plants-note").textContent = "Loading…";
    api("/api/admin/plants").then(function (r) {
      box.textContent = "";
      var waiting = r.plants.filter(function (p) { return p.status === "pending"; }).length;
      $("#adm-plants-note").textContent = r.plants.length + " typed plants · " + waiting + " waiting for you. Approve only when the facts match a trusted source (WUCOLS, Cal-IPC, ASPCA).";
      if (!r.plants.length) { box.appendChild(el("p", { className: "hint" }, "No typed plants yet.")); }
      r.plants.forEach(function (row) { box.appendChild(plantRow(row)); });
    }).catch(function (err) { $("#adm-plants-note").textContent = err.message; });
  }

  function plantRow(row) {
    var f = row.facts || {}, p = row.plant || {};
    var card = el("div", { className: "adm-card adm-plant adm-plant-" + row.status });
    var head = el("div", { className: "adm-plant-head" });
    head.appendChild(el("strong", null, p.name + " "));
    head.appendChild(el("em", null, p.botanical));
    head.appendChild(el("span", { className: "adm-badge" }, row.status));
    card.appendChild(head);
    card.appendChild(el("p", { className: "hint" }, "Typed as \"" + row.query + "\" · " + when(row.created_at)));
    var bloom = f.bloom ? f.bloom.from + "–" + f.bloom.to + " " + f.bloom.what : "none";
    var lines = [
      "Type: " + (f.type || "?") + " · " + (p.size || "") + " · sun: " + (f.sun || "?") + " · " + (LEAF[f.leaf] || f.leaf || "?"),
      "Leaves: " + (f.foliage || "?") + " · flowers: " + bloom + (f.fall ? " · fall: " + f.fall : ""),
      "AI water guess: " + (f.water_ai || "unsure") + " (never counted for the rebate until approved with a WUCOLS rating) · pet: " +
        (f.pet === "T" ? "AI says toxic" : "AI says not toxic or unsure") + " · invasive: " + (f.invasive ? "AI says listed" : "AI says no"),
      f.note ? "Note: " + f.note : ""
    ];
    lines.forEach(function (t) { if (t) { card.appendChild(el("p", null, t)); } });
    var actions = el("div", { className: "button-row" });
    [["approve", "Approve"], ["reject", "Reject"], ["pending", "Back to pending"]].forEach(function (a) {
      if ((a[0] === "approve" && row.status === "approved") || (a[0] === "reject" && row.status === "rejected") ||
          (a[0] === "pending" && row.status === "pending")) { return; }
      var b = el("button", { type: "button", className: a[0] === "approve" ? "primary" : "secondary" }, a[1]);
      b.addEventListener("click", function () {
        b.disabled = true;
        api("/api/admin/plants", { method: "POST", body: { id: row.id, action: a[0] } })
          .then(loadPlants, function (err) { b.disabled = false; alertLine(card, err.message); });
      });
      actions.appendChild(b);
    });
    card.appendChild(actions);
    return card;
  }

  function alertLine(card, text) {
    var p = card.querySelector(".adm-err") || card.appendChild(el("p", { className: "adm-err" }));
    p.textContent = text;
  }

  // ---------- help chats ----------
  function loadChats() {
    var box = $("#adm-chats");
    $("#adm-chats-note").textContent = "Loading…";
    api("/api/admin/chats").then(function (r) {
      box.textContent = "";
      var handoffs = r.chats.filter(function (c) { return c.handoff_at; }).length;
      $("#adm-chats-note").textContent = r.chats.length + " conversations in the last 90 days (newest 100) · " + handoffs + " sent to you";
      if (!r.chats.length) { box.appendChild(el("p", { className: "hint" }, "No chats yet.")); }
      r.chats.forEach(function (c) {
        var d = el("details", { className: "card adm-chat" });
        var s = el("summary");
        var first = (c.turns.filter(function (t) { return t.role === "user"; })[0] || {}).text || "(no question)";
        s.appendChild(el("span", { className: "adm-chat-q" }, first.length > 110 ? first.slice(0, 110) + "…" : first));
        s.appendChild(el("span", { className: "hint" }, when(c.updated_at, true) + " · " + (c.page || "") + " · " + (function (n) { return n + (n === 1 ? " question" : " questions"); })(c.turns.filter(function (t) { return t.role === "user"; }).length)));
        if (c.email) {
          var who = el("button", { type: "button", className: "link" }, c.email);
          who.addEventListener("click", function (e) { e.preventDefault(); lookup(c.email); });
          s.appendChild(who);
        } else { s.appendChild(el("span", { className: "adm-tag" }, "visitor")); }
        if (c.handoff_at) { s.appendChild(el("span", { className: "adm-status adm-status-wait" }, "Sent to you")); }
        else if (c.handoff_suggested) { s.appendChild(el("span", { className: "adm-tag" }, "offered handoff")); }
        d.appendChild(s);
        c.turns.forEach(function (t) {
          d.appendChild(el("p", { className: "adm-chat-turn adm-chat-" + t.role }, (t.role === "user" ? "Visitor: " : "Assistant: ") + t.text));
        });
        box.appendChild(d);
      });
    }).catch(function (err) { $("#adm-chats-note").textContent = err.message; });
  }

  // ---------- one homeowner ----------
  function lookup(email) {
    showTab("lookup");
    $("#adm-lookup").email.value = email;
    loadUser(email);
  }

  function loadUser(email) {
    status("#adm-lookup-status", "Looking up…", true);
    $("#adm-user").hidden = true;
    api("/api/admin/user?email=" + encodeURIComponent(email)).then(function (u) {
      current = u;
      status("#adm-lookup-status", "", true);
      renderUser(u);
    }).catch(function (err) { status("#adm-lookup-status", err.message, false); });
  }

  function renderUser(u) {
    var dl = $("#adm-account");
    dl.textContent = "";
    [["Email", u.email], ["Status", u.status === "verified" ? "Signed in at least once" : "Never confirmed sign-in"],
     ["Joined", when(u.created_at)], ["First sign-in", when(u.verified_at)],
     ["Updates emails", u.updates_opt_in ? "Opted in" : "No"], ["Designs today", String(u.designs_today)]]
      .forEach(function (row) { dl.appendChild(el("dt", {}, row[0])); dl.appendChild(el("dd", {}, row[1])); });
    $("#adm-stripe").href = "https://dashboard.stripe.com/search?query=" + encodeURIComponent(u.email);

    var p = u.pass;
    var state = $("#adm-pass-state");
    state.className = "adm-pass-state " + (p.active ? "on" : "off");
    state.textContent = p.active ? "Active until " + when(p.until) + "." :
      (p.until ? "Ended " + when(p.until) + "." : "No pass.") +
      (p.pending_at ? " Payment pending since " + when(p.pending_at, true) + ": check Stripe." : "");
    $("#adm-pass-revoke").hidden = !p.active;
    resetRevoke();
    status("#adm-pass-status", "");

    var orders = $("#adm-orders");
    orders.textContent = "";
    if (!u.orders.length) { orders.appendChild(el("li", { className: "hint" }, "No orders.")); }
    u.orders.forEach(function (o) {
      var li = el("li");
      li.appendChild(el("strong", {}, o.status === "paid" ? "Paid " + when(o.paid_at, true) : "Checkout started " + when(o.created_at, true) + " (not paid)"));
      li.appendChild(el("div", { className: "hint adm-mono" }, "Order " + o.id + (o.payment_ref ? " · " + o.payment_ref : "")));
      orders.appendChild(li);
    });

    var list = $("#adm-designs");
    list.textContent = "";
    if (!u.designs.length) { list.appendChild(el("p", { className: "hint" }, "No designs in the last 90 days.")); }
    u.designs.forEach(function (d) { list.appendChild(designCard(d)); });
    $("#adm-user").hidden = false;
  }

  function designCard(d) {
    var card = el("article", { className: "card adm-design" });
    if (d.after_url) {
      var a = el("a", { href: d.after_url, target: "_blank", rel: "noopener" });
      a.appendChild(el("img", { src: d.after_url, alt: "Design", loading: "lazy" }));
      card.appendChild(a);
    }
    var body = el("div", { className: "adm-design-body" });
    var h = el("h3", {}, (d.area || "Design") + (d.style ? ": " + d.style : ""));
    body.appendChild(h);
    var meta = el("p", { className: "hint" });
    meta.appendChild(statusBadge(d.status));
    meta.appendChild(document.createTextNode(" " + when(d.created_at, true) + (d.variant_of ? " · another version" : "")));
    body.appendChild(meta);
    if (d.message && d.status !== "done") { body.appendChild(el("p", { className: "hint" }, d.message)); }
    if (d.before_url) {
      var before = el("a", { href: d.before_url, target: "_blank", rel: "noopener" }, "Before photo");
      var p0 = el("p", { className: "hint" });
      p0.appendChild(before);
      body.appendChild(p0);
    }
    if (d.quote) {
      var q = d.quote;
      body.appendChild(el("p", { className: "adm-quote" }, "Quote request " + when(q.at, true) + ": " +
        [q.name, q.phone, q.zip, q.timeline].filter(Boolean).join(" · ") +
        ". To: " + (q.partners || "—") + (q.match_me ? " + match me" : "") + (q.notes ? ". Notes: " + q.notes : "")));
    }
    if (d.share) {
      var row = el("p", { className: "adm-share" });
      var link = el("a", { href: d.share.url, target: "_blank", rel: "noopener" }, d.share.url.replace("https://", ""));
      row.appendChild(el("span", {}, "Shared: "));
      row.appendChild(link);
      var off = el("button", { type: "button", className: "link adm-danger-link" }, "Turn off link");
      off.addEventListener("click", function () {
        if (off.dataset.armed !== "1") { off.dataset.armed = "1"; off.textContent = "Click again to turn it off"; return; }
        off.disabled = true;
        api("/api/admin/share/remove", { method: "POST", body: { shareId: d.share.url.split("/s/")[1] } }).then(function () {
          row.textContent = "Share link turned off (gone from the web within 10 minutes).";
        }).catch(function (err) { off.disabled = false; row.appendChild(el("span", { className: "form-status error" }, " " + err.message)); });
      });
      row.appendChild(document.createTextNode(" "));
      row.appendChild(off);
      body.appendChild(row);
    }
    card.appendChild(body);
    return card;
  }

  function resetRevoke() {
    var b = $("#adm-pass-revoke");
    b.dataset.armed = "";
    b.textContent = "End pass now";
  }

  function wire() {
    $("#adm-signin-btn").addEventListener("click", signIn);
    $("#adm-signout").addEventListener("click", signOut);
    $("#adm-refresh").addEventListener("click", loadSummary);
    $("#adm-chats-refresh").addEventListener("click", loadChats);
    $("#adm-plants-refresh").addEventListener("click", loadPlants);
    $$(".adm-range .adm-tab").forEach(function (b) {
      b.addEventListener("click", function () {
        state.range = b.dataset.range;
        $$(".adm-range .adm-tab").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        renderFunnel();
      });
    });
    $$("#adm-nav .adm-tab").forEach(function (b) { b.addEventListener("click", function () { showTab(b.dataset.tab); }); });
    $("#adm-lookup").addEventListener("submit", function (e) {
      e.preventDefault();
      var email = this.email.value.trim();
      if (!email) { status("#adm-lookup-status", "Enter an email address.", false); return; }
      loadUser(email);
    });
    $("#adm-pass-grant").addEventListener("click", function () {
      var button = this, days = parseInt($("#adm-pass-days").value, 10);
      if (!current) { return; }
      if (!(days >= 1 && days <= 365)) { status("#adm-pass-status", "Days must be 1 to 365.", false); return; }
      button.disabled = true;
      api("/api/admin/pass", { method: "POST", body: { email: current.email, action: "grant", days: days, sendEmail: $("#adm-pass-email").checked } })
        .then(function (r) { status("#adm-pass-status", "Pass active until " + r.label + ".", true); return loadUserQuiet(); })
        .catch(function (err) { status("#adm-pass-status", err.message, false); })
        .then(function () { button.disabled = false; });
    });
    $("#adm-pass-revoke").addEventListener("click", function () {
      var button = this;
      if (!current) { return; }
      if (button.dataset.armed !== "1") { button.dataset.armed = "1"; button.textContent = "Click again to end it"; return; }
      button.disabled = true;
      api("/api/admin/pass", { method: "POST", body: { email: current.email, action: "revoke" } })
        .then(function () { status("#adm-pass-status", "Pass ended. Refund the payment in Stripe if you haven't.", true); return loadUserQuiet(); })
        .catch(function (err) { status("#adm-pass-status", err.message, false); })
        .then(function () { button.disabled = false; resetRevoke(); });
    });
  }

  function loadUserQuiet() {
    var keep = $("#adm-pass-status").textContent, ok = $("#adm-pass-status").classList.contains("ok");
    return api("/api/admin/user?email=" + encodeURIComponent(current.email)).then(function (u) {
      current = u;
      renderUser(u);
      status("#adm-pass-status", keep, ok);
    });
  }

  // ---------- start ----------
  wire();
  fetch("/admin-config.json", { cache: "no-store" }).then(function (r) {
    if (!r.ok) { throw new Error("Admin sign-in isn't set up yet (deploy the stack)."); }
    return r.json();
  }).then(function (c) {
    config = c;
    var params = new URLSearchParams(window.location.search);
    if (params.get("error")) {
      history.replaceState(null, "", "/admin.html");
      return showSignIn(params.get("error_description") || "Sign-in was cancelled.");
    }
    var start = params.get("code") ? finishSignIn(params) : Promise.resolve(saved());
    return start.then(function (t) {
      if (!t) { return showSignIn(); }
      var c2 = claims(t.id || "");
      $("#adm-who").textContent = c2.email || "";
      showTab("dashboard");
    });
  }).catch(function (err) { showSignIn(err.message); });
})();
