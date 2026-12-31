// The design app. Plain JavaScript, no build step.
// Flow: choose photo -> browser prepares it (resize, re-encode = no EXIF) and checks
// light/sharpness -> upload -> server photo check (is it a yard, size estimate,
// privacy flags, pre-filled choices) -> preferences -> design -> result.
(function () {
  "use strict";

  var MAX_SIDE = 1536;      // long side sent to the server
  var MIN_SIDE = 320;
  var MAX_ASPECT = 2.5;     // the image model's limit
  var POLL_MS = 3000;
  var POLL_LIMIT_MS = 6 * 60 * 1000;

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var state = { me: null, photo: null, check: null, blob: null, editPrefs: null, pollTimer: null, design: null, replace: {},
                chosen: [], swaps: {}, adds: [] };

  // v24.3: design.html?internal=on marks this device as the founder's, so its visits and designs stay
  // out of the admin counts (and the account it signs in with, from any device). ?internal=off undoes it.
  (function () {
    var m = /[?&]internal=(on|off)/.exec(window.location.search);
    if (!m) { return; }
    document.cookie = "yv_internal=" + (m[1] === "on" ? "1; Max-Age=31536000" : "; Max-Age=0") + "; Path=/; Secure; SameSite=Lax";
    state.flash = m[1] === "on" ? "This device is now left out of the YardViz counts." : "This device is counted again.";
  })();

  // v24: a style picked on the home page (/design.html?style=...) is the one the form starts with.
  (function () {
    var m = /[?&]style=([a-z_]+)/.exec(window.location.search);
    if (m && document.querySelector('#design-form input[name=style][value="' + m[1] + '"]')) { state.startStyle = m[1]; }
    if ((m || /[?&]internal=/.test(window.location.search)) && window.history && history.replaceState) {
      history.replaceState(null, "", window.location.pathname + window.location.hash);
    }
  })();

  // ---------- API ----------
  function api(path, options) {
    options = options || {};
    var init = { method: options.method || "GET", headers: {}, credentials: "same-origin" };
    if (options.body) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    return fetch(path, init).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (response.status === 401) {
          showView("signin");
          var signedOut = new Error(body.error || "Please sign in again.");
          signedOut.signedOut = true;      // v28.8: the sign-in view is showing, so nobody should replace it
          throw signedOut;
        }
        if (response.status === 429) { throw new Error("Lots of requests right now. Please try again in a minute."); }
        if (!response.ok) { throw new Error(body.error || "Something went wrong. Please try again."); }
        return body;
      });
    });
  }

  // Funnel counts (ADR-0016): fire and forget, never blocks the page.
  function track(name) {
    try {
      fetch("/api/event", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name }), keepalive: true }).catch(function () {});
    } catch (e) { /* ignore */ }
  }

  // ---------- views ----------
  function showView(name) {
    $("#loading").hidden = true;
    $$(".view").forEach(function (v) { v.hidden = v.id !== "view-" + name; });
    window.scrollTo(0, 0);
  }

  function setStatus(el, text, kind) {
    el.textContent = text || "";
    el.className = "form-status " + (kind || "");
  }

  function route() {
    clearTimeout(state.pollTimer);
    // A note carried across one page change ("Design deleted."), then gone.
    $("#flash").hidden = !state.flash;
    $("#flash").textContent = state.flash || "";
    state.flash = null;
    var hash = window.location.hash;
    var d = /^#d=([0-9a-f]{32})(&plants)?$/.exec(hash);
    var p = /^#p=([0-9a-f]{32})$/.exec(hash);
    var buy = /^#pass=([0-9a-f]{32})$/.exec(hash);
    state.buyFor = null;
    // &plants: from the rebate pack, straight to changing the plants. The address goes back to the design's own.
    state.toPlants = d && d[2] ? d[1] : null;
    if (state.toPlants) { history.replaceState(null, "", window.location.pathname + "#d=" + d[1]); }
    if (d) { loadDesign(d[1], Date.now()); }
    else if (p) { reopenPhoto(p[1]); }
    else if (hash === "#signin") { showSignin(state.signinNote || ""); state.signinNote = null; }
    else if ((hash === "#pass" || buy) && state.me.guest) {
      showSignin("Add your email first: the Project Pass belongs to your account. Then you'll go to checkout.", "pass");
    }
    else if (buy) {
      // Signed in from a design's Pass button: show that design, then open checkout.
      // The address becomes the design's own, so Back from Stripe doesn't loop.
      history.replaceState(null, "", window.location.pathname + "#d=" + buy[1]);
      state.buyFor = buy[1];
      loadDesign(buy[1], Date.now());
    }
    else {
      showNew(true);
      if (hash === "#sample") {  // v24.2: the sample yard is the demo (old links and pins)
        window.location.replace("/demo.html");
        return;
      }
      if (hash === "#pass") {
        // "Get the Project Pass" from the home page or a result page goes straight to
        // checkout. Drop the #pass first, so coming back from Stripe doesn't loop.
        history.replaceState(null, "", window.location.pathname);
        var pass = state.me.pass || {};
        if (passOffer()) { $("#pass-card").hidden = false; startCheckout($("#pass-btn"), $("#pass-status"), $("#pass-card")); }
        else {
          var note = $("#pass-note");
          note.textContent = pass.active_until
            ? "You already have the Project Pass, active until " + pass.active_until_label + "."
            : "The Project Pass isn't available right now. Please try again later, or email grant@yardviz.com.";
          note.hidden = false;
          note.scrollIntoView({ block: "center" });
        }
      }
    }
  }

  function start() {
    api("/api/me").then(function (me) {
      state.me = me;
      $(".account").hidden = false;
      $(".who").textContent = me.guest ? "" : me.email;
      $("#signout").textContent = me.guest ? "Sign in" : "Sign out";
      takeChoices();
      loadHome().then(route);
    }).catch(function () { /* 401 already showed the sign-in view */ });
    window.addEventListener("hashchange", route);
    $("#signout").addEventListener("click", function () {
      if (state.me && state.me.guest) { window.location.hash = "signin"; return; }
      api("/api/auth/logout", { method: "POST" }).then(function () { window.YVSignedOut(); window.location.href = "/"; });
    });
  }

  // next: "pass" when they're signing in to buy, so the emailed link goes on to checkout.
  function showSignin(note, next) {
    var form = $("#view-signin form");
    if (next) { form.setAttribute("data-next", next); } else { form.removeAttribute("data-next"); }
    var el = $("#signin-note");
    el.textContent = note || "";
    el.hidden = !note;
    showView("signin");
  }

  function passOffer() {
    var pass = state.me && state.me.pass;
    return pass && pass.available && !pass.active_until && !pass.pending ? pass : null;
  }

  function refreshPass() {
    var me = state.me, pass = me.pass || {};
    var offer = passOffer();
    // Ask for money only once there's a reason: today's free designs are used up.
    // Otherwise the offer waits for the result page, right under the design.
    $("#pass-card").hidden = !offer || me.designs_left_today > 0 || !!me.guest;
    if (offer) {
      $("#pass-price").textContent = offer.price;
      $("#pass-per-day").textContent = offer.designs_per_day;
      $("#pass-total").textContent = offer.designs_total || 60;
      $("#pass-days").textContent = offer.days;
    }
    var owned = $("#pass-owned");
    if (pass.active_until) {
      $("#pass-owned-title").textContent = "Your Project Pass is active";
      $("#pass-owned-text").textContent = (pass.designs_left === null || pass.designs_left === undefined
        ? me.designs_left_today + " left today (up to " + pass.designs_per_day + " a day). It runs until "
        : pass.designs_left + (pass.designs_left === 1 ? " design" : " designs") + " left on your Pass, " +
          Math.min(me.designs_left_today, pass.designs_left) + " of them today (up to " + pass.designs_per_day + " a day). It runs until ") +
        pass.active_until_label + ". The daily count starts over each night. No automatic renewal.";
    } else if (pass.pending) {
      $("#pass-owned-title").textContent = "Payment received, thank you";
      $("#pass-owned-text").textContent = "We're switching on your Project Pass, usually within a few hours and " +
        "always within one business day. We'll email you when it's on. Your free designs work in the meantime.";
    }
    owned.hidden = !(pass.active_until || pass.pending);
    renderPickPlants();
    return pass;
  }

  // ---------- My home (ADR-0020) ----------
  var KINDS = [["front", "Front yard"], ["back", "Back yard"], ["left", "Left side yard"], ["right", "Right side yard"],
               ["strip", "Parkway strip"]];
  var CONNECTS = { front: ["left", "right", "strip"], back: ["left", "right"], left: ["front", "back"],
                   right: ["front", "back"], strip: ["front"] };
  var NEXT_ORDER = ["front", "back", "left", "right"];
  var SIDE_KEEP = ["AC unit", "Side gate", "Trash bins", "Hose bib", "Gas and water meters"];

  function loadHome() {
    if (!state.me || state.me.guest || !state.me.email) { state.home = null; return Promise.resolve(null); }
    return api("/api/home").then(function (r) { state.home = r.home; return r.home; },
                                 function () { state.home = null; return null; });
  }

  function homeArea(id) {
    return (state.home && state.home.areas.filter(function (a) { return a.id === id; })[0]) || null;
  }

  function kindLabel(kind) {
    var k = KINDS.filter(function (x) { return x[0] === kind; })[0];
    return k ? k[1] : "Area";
  }

  function slugArea(label) {
    return "other-" + (String(label || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 30) || "area");
  }

  function guessArea(area) {
    if (area === "side") { return homeArea("left") && !homeArea("right") ? "right" : "left"; }
    return area === "front" || area === "back" ? area : null;
  }

  function areaOptions() {
    var out = [], seen = {};
    (state.home ? state.home.areas : []).forEach(function (a) {
      out.push({ id: a.id, kind: a.kind, label: a.label, area: a });
      seen[a.id] = true;
    });
    KINDS.forEach(function (k) { if (!seen[k[0]]) { out.push({ id: k[0], kind: k[0], label: k[1], area: null }); } });
    out.push({ id: "other-new", kind: "other", label: "Add an area", add: true });
    return out;
  }

  // What an area meets: named areas say for themselves (the "Does it meet another
  // area?" choice); the front and back also meet the named areas that chose them.
  function connectsFor(a) {
    if (a.kind === "other") {
      var r = $("#design-form input[name=connectsTo]:checked");
      return r && r.value !== "none" ? [r.value] : [];
    }
    var h = homeArea(a.id);
    if (h && h.connects_to) { return h.connects_to; }
    var out = (CONNECTS[a.kind] || []).slice();
    (state.home ? state.home.areas : []).forEach(function (x) {
      if (x.kind === "other" && (x.connects_to || []).indexOf(a.id) >= 0) { out.push(x.id); }
    });
    return out;
  }

  function connectsNote(kind) {
    var c = connectsFor({ id: kind, kind: kind }).map(homeArea).filter(function (a) { return a && a.pick; })[0];
    return c ? "Connects to your " + c.label : "";
  }

  // ---------- views of one area (ADR-0021) ----------
  var MAX_VIEWS = 4;
  function viewsOf(a) { return (a && a.views) || []; }
  function viewName(a, v) {
    var i = viewsOf(a).indexOf(v);
    return v.label || (i <= 0 ? "First view" : "View " + (i + 1));
  }
  // In a sentence: "your Left of the driveway view", or "your first view" when it has no name.
  function viewPhrase(a, v) { return v.label ? v.label + " view" : viewName(a, v).toLowerCase(); }
  function findView(a, id) { return viewsOf(a).filter(function (v) { return v.id === id; })[0] || null; }

  // ADR-0070: a photo of a workplace isn't a view of the home, and doesn't match one.
  // ADR-0071: outdoors, but little open ground. The visitor highlights the area; YardViz doesn't pick one.
  function needsArea() { return !!(state.check && state.check.needs_area); }
  function notHome() { return !!(state.check && state.check.not_home); }

  function renderViews(a) {
    var h = a.id === "other-new" ? null : homeArea(a.id);
    var views = viewsOf(h).filter(function (v) { return v.versions > 0; });
    var editing = !!state.formEdit && state.formEdit.area === a.id;
    var set = $("#view-set");
    set.hidden = !views.length || editing || notHome();
    var box = $("#view-list");
    box.textContent = "";
    if (set.hidden) { onViewChange(); return; }
    var guess = state.viewGuess && state.viewGuess.area === a.id ? state.viewGuess.view : null;
    var wanted = state.nextView === "new" ? "new" : guess || (views.length < MAX_VIEWS ? "new" : views[0].id);
    $("#view-legend").textContent = "Which view of your " + h.label.toLowerCase() + " is this photo?";
    $("#view-intro").textContent = "A wide yard can take a few photos. Each one is a view, and all views of one yard " +
      "are designed as one garden.";
    var cards = views.map(function (v) { return { id: v.id, name: viewName(h, v), view: v }; });
    if (views.length < MAX_VIEWS) {
      cards.push({ id: "new", name: "A new view of your " + h.label.toLowerCase(), add: true });
    }
    cards.forEach(function (c) {
      var label = document.createElement("label");
      label.className = "area-card" + (c.add ? " area-add" : "");
      var input = document.createElement("input");
      input.type = "radio"; input.name = "view"; input.value = c.id;
      input.checked = c.id === wanted;
      label.appendChild(input);
      var thumb = document.createElement("span");
      thumb.className = "area-thumb";
      thumb.setAttribute("aria-hidden", "true");
      if (c.view && c.view.pick && c.view.pick.after_url) {
        var img = document.createElement("img");
        img.src = c.view.pick.after_url; img.alt = "";
        thumb.appendChild(img);
      } else { thumb.textContent = "+"; }
      label.appendChild(thumb);
      var text = document.createElement("span");
      text.className = "area-text";
      var name = document.createElement("strong");
      name.textContent = c.name;
      text.appendChild(name);
      if (c.id === guess) {
        var tag = document.createElement("span");
        tag.className = "area-tag";
        tag.textContent = "From your photo";
        text.appendChild(tag);
      }
      var status = document.createElement("span");
      status.className = "area-status";
      status.textContent = c.add ? "A different spot, like by the porch or the other side of the driveway"
        : c.view.versions + (c.view.versions === 1 ? " version" : " versions") + (c.view.pick ? " · ★ pick chosen" : "");
      text.appendChild(status);
      label.appendChild(text);
      box.appendChild(label);
    });
    onViewChange();
  }

  // The view chosen for this photo: {id, isNew}, or null when the area has no views yet
  // (its first photo is its first view) or this is a change to an existing design.
  function chosenView() {
    if ($("#view-set").hidden) {
      var a = chosenArea();
      return state.formEdit && state.formEdit.area === a.id ? { id: state.formEdit.view, isNew: false } : null;
    }
    var r = $("#design-form input[name=view]:checked");
    return r ? { id: r.value, isNew: r.value === "new" } : { id: "", isNew: false };
  }

  function onViewChange() {
    var a = chosenArea();
    var h = homeArea(a.id);
    var v = chosenView();
    var isNew = !!(v && v.isNew);
    $("#view-name-row").hidden = !isNew;
    var first = viewsOf(h)[0];
    $("#first-view-row").hidden = !isNew || !first || !!first.label;
    var note = $("#view-note");
    var other = h && viewsOf(h).filter(function (x) { return x.pick && (!v || x.id !== v.id); })[0];
    note.textContent = !v || $("#view-set").hidden ? "" : isNew
      ? "A new view starts from your " + h.label.toLowerCase() + "'s style, plants and materials, so it fits the views you already have."
      : other ? "A new version of this view. It keeps matching your " + viewPhrase(h, other) + ": same plants, mulch and path."
        : "A new version of this view.";
    note.hidden = !note.textContent;
    renderMatch(a, false, null);
  }

  function renderAreaPicker(selectedId, guessId) {
    var box = $("#area-list");
    box.textContent = "";
    var options = areaOptions();
    if (!options.some(function (o) { return o.id === selectedId; })) { selectedId = "front"; }
    options.forEach(function (o) {
      var label = document.createElement("label");
      label.className = "area-card" + (o.add ? " area-add" : "");
      var input = document.createElement("input");
      input.type = "radio"; input.name = "area"; input.value = o.kind;
      input.dataset.id = o.id; input.dataset.label = o.add ? "" : o.label;
      input.checked = o.id === selectedId;
      label.appendChild(input);
      var thumb = document.createElement("span");
      thumb.className = "area-thumb";
      thumb.setAttribute("aria-hidden", "true");
      if (o.area && o.area.pick && o.area.pick.after_url) {
        var img = document.createElement("img");
        img.src = o.area.pick.after_url; img.alt = "";
        thumb.appendChild(img);
      } else { thumb.textContent = "+"; }
      label.appendChild(thumb);
      var text = document.createElement("span");
      text.className = "area-text";
      var name = document.createElement("strong");
      name.textContent = o.label;
      text.appendChild(name);
      if (o.id === guessId) {
        var tag = document.createElement("span");
        tag.className = "area-tag";
        tag.textContent = "From your photo";
        text.appendChild(tag);
      }
      var status = document.createElement("span");
      status.className = "area-status";
      var nViews = o.area ? viewsOf(o.area).length : 0;
      status.textContent = o.add ? "Name it yourself, like Pool area" : o.area
        ? (nViews > 1 ? nViews + " views · " : "") + o.area.versions + (o.area.versions === 1 ? " version" : " versions") +
          (o.area.pick ? " · ★ pick chosen" : "")
        : (connectsNote(o.kind) || "Not started");
      text.appendChild(status);
      label.appendChild(text);
      box.appendChild(label);
    });
  }

  function chosenArea() {
    var r = $("#design-form input[name=area]:checked");
    return r ? { id: r.dataset.id, kind: r.value, label: r.dataset.label } : { id: "front", kind: "front", label: "Front yard" };
  }

  function onAreaChange(initial, prefs) {
    var a = chosenArea();
    var form = $("#design-form");
    $("#area-name-row").hidden = a.id !== "other-new";
    $("#connects-row").hidden = a.kind !== "other";
    if (a.kind === "other") {
      var h = homeArea(a.id), c = (h && h.connects_to) || [];
      setRadio(form, "connectsTo", c.indexOf("front") >= 0 ? "front" : c.indexOf("back") >= 0 ? "back" : "none");
    }
    var side = a.kind === "left" || a.kind === "right";
    $("#side-set").hidden = !side;
    syncSideKeep(side, prefs);
    if (side && !prefs) {
      var turf = $("input[name=features][value=synthetic_turf]", form);
      if (turf) { turf.checked = false; }
    }
    fitFeatures(initial);
    state.matchPrefs = prefs;
    renderViews(a);
    updatePathHint();
    updateBackHint();
    renderAreaSummary();
    if (!initial) { updateMoreSummary(); }
  }

  // "Features you'd like" follows the yard (ADR-0046): what doesn't belong in this kind of yard isn't offered.
  var NOT_IN = { front: ["fire_pit"], strip: ["fire_pit", "patio_seating", "vegetable_beds", "seat_walls", "fountain"],
                 side: ["fire_pit", "patio_seating", "shade_tree", "seat_walls", "fountain"] };
  var ALREADY = {
    fire_pit: /fire ?(pit|place|table)/i,
    vegetable_beds: /(raised|vegetable|veggie|garden) (wooden |wood )?(bed|box)|planter box/i,
    seat_walls: /(seat|sitting|low stone|garden) ?walls?/i,
    fountain: /fountain|water feature/i,
    synthetic_turf: /(artificial|synthetic|fake) (turf|grass|lawn)/i,
    shade_tree: /^(?!.*\b(background|beyond|behind|over the fence|neighbou?r|next door)\b).*\b(large|mature|big|tall|shade)\b.*\btree/i,
    lighting: /\b(path|landscape|outdoor|garden|string) light/i
  };

  function yardFacts(check, prefs) {
    var fill = check.prefill || {};
    return { walk: fill.entry_walk === "good", things: (check.built || []).concat(fill.keep_candidates || []),
             room: fill.sqft_high || 0, chosen: (prefs && prefs.features) || [], saved: (prefs && prefs.sqft) || 0, all: false,
             area: fill.area || "", ideas: fill.feature_ideas || [], trees: fill.trees || "" };
  }

  /** Why a feature isn't offered: "yard" (wrong kind of yard), "photo" (it's there already, or there's no room), or "". */
  function whyNot(feature, kind, facts) {
    // A wall and a fountain in a small front yard were drawn on the walk to the door, 9 times of 9 (ADR-0063). The size in the form counts,
    // so a design that has them loses them when its yard turns out to be small.
    var size = kind === "front" ? facts.size || facts.room : 0;
    var tooSmall = size && size < 300 && (feature === "seat_walls" || feature === "fountain");
    if (tooSmall && !facts.all && facts.saved >= 300) { return "photo"; }
    if (facts.chosen.indexOf(feature) >= 0) { return ""; }  // changing a design that has it
    if ((NOT_IN[kind === "left" || kind === "right" ? "side" : kind] || []).indexOf(feature) >= 0) { return "yard"; }
    if (facts.all) { return ""; }
    if (feature === "path_walkway" && kind === "front" && facts.walk) { return "photo"; }
    if (feature === "shade_tree" && (facts.trees === "none" || facts.trees === "small")) { return ""; }  // the one named isn't in this yard
    if (ALREADY[feature] && facts.things.some(function (t) { return ALREADY[feature].test(t); })) { return "photo"; }
    if (tooSmall) { return "photo"; }
    if (facts.room && ((feature === "fire_pit" && facts.room < 300) || (feature === "patio_seating" && facts.room < 150) ||
                       (feature === "seat_walls" && kind !== "front" && facts.room < 300))) { return "photo"; }
    return "";
  }

  function fitFeatures(initial) {
    var form = $("#design-form"), kind = chosenArea().kind, facts = state.yardFacts || yardFacts({}), left = [];
    var typed = parseInt(form.elements.sqft.value, 10);
    facts.size = typed >= 50 ? typed : 0;
    $$("input[name=features]", form).forEach(function (input) {
      var why = whyNot(input.value, kind, facts);
      // A walk to the front door, suggested from the photo, is only for a front yard.
      var off = !!why || (input.value === "path_walkway" && !!state.pathSuggested && kind !== "front");
      if (initial) { input.dataset.was = ""; }
      if (off && input.checked) { input.checked = false; if (!initial) { input.dataset.was = "1"; } }
      else if (!off && input.dataset.was) { input.checked = true; input.dataset.was = ""; }  // back to the first yard
      input.parentNode.hidden = !!why;
      if (why === "photo") { left.push(labelOf(form, "features", input.value)); }
    });
    layFeatures();
    $("#features-left").hidden = !left.length;
    $("#features-left-text").textContent = "Left out because your photo shows it already, or the yard is too small for it: " + left.join(", ") + ".";
  }

  // The low end of what each feature adds (estimate.FEATURE_ADDERS), and the top of each budget (options.BUDGETS).
  var FEATURE_FROM = { patio_seating: 2500, path_walkway: 1200, shade_tree: 400, vegetable_beds: 800, lighting: 1500, fire_pit: 1500,
                       seat_walls: 2000, fountain: 1500, synthetic_turf: 2000, drip_irrigation: 1000 };
  var BUDGET_TOP = { under_5k: 5000, "5k_15k": 15000, "15k_30k": 30000 };

  /** Alone it would take more than a quarter of the budget, and the planting has to fit in it too. */
  function overBudget(feature, budget) {
    return !!BUDGET_TOP[budget] && FEATURE_FROM[feature] > BUDGET_TOP[budget] / 4;
  }

  /** The photo's ideas for this kind of yard that the visitor can still pick (ADR-0048). */
  function ideasFor(kind, facts, budget) {
    var yard = kind === "left" || kind === "right" ? "side" : kind;
    if (!facts.area || facts.area !== yard) { return []; }  // corrected: the reasons were about another yard
    return facts.ideas.filter(function (i) { return !whyNot(i.feature, kind, facts) && !overBudget(i.feature, budget); }).slice(0, 3);
  }

  /** Suggested first, then the rest, then what may not fit the budget. Nothing is ticked for the visitor: it adds cost. */
  function layFeatures() {
    var form = $("#design-form"), facts = state.yardFacts || yardFacts({});
    var picked = $("input[name=budget]:checked", form), budget = picked ? picked.value : "";
    var ideas = ideasFor(chosenArea().kind, facts, budget), over = 0;
    var labels = {};
    $$("input[name=features]", form).forEach(function (i) { labels[i.value] = i.parentNode; });
    Object.keys(FEATURE_FROM).forEach(function (f) {
      var label = labels[f], high = overBudget(f, budget), why = $(".idea-why", label);
      if (why) { why.remove(); }
      if (high && !label.hidden) { over += 1; }
      $(high ? "#features-over" : "#features-rest").appendChild(label);
    });
    ideas.forEach(function (idea) {
      var why = document.createElement("span");
      why.className = "idea-why";
      why.textContent = idea.why;
      labels[idea.feature].appendChild(why);
      $("#features-ideas").appendChild(labels[idea.feature]);
    });
    $("#ideas").hidden = !ideas.length;
    $("#features-over-set").hidden = !over;
  }

  function syncSideKeep(side, prefs) {
    var box = $("#keep-options");
    $$("label[data-side]", box).forEach(function (l) { l.remove(); });
    if (side) {
      var have = $$("input[name=keep]", box).map(function (i) { return i.value; });
      SIDE_KEEP.forEach(function (name) {
        if (have.indexOf(name) >= 0) { return; }
        var label = document.createElement("label");
        label.className = "chip";
        label.dataset.side = "1";
        var input = document.createElement("input");
        input.type = "checkbox"; input.name = "keep"; input.value = name;
        input.checked = prefs ? (prefs.keep || []).indexOf(name) >= 0 : name !== "Gas and water meters";
        var span = document.createElement("span");
        span.textContent = name;
        label.appendChild(input); label.appendChild(document.createTextNode(" ")); label.appendChild(span);
        box.appendChild(label);
      });
    }
    $("#keep-set").hidden = !$$("input[name=keep]", box).length;
  }

  // What a new design matches: another view of the same area first (one garden),
  // else the first connected area with a pick.
  function matchSource(a) {
    if (!state.home) { return null; }
    var own = a.id === "other-new" ? null : homeArea(a.id);
    var v = chosenView();
    var other = viewsOf(own).filter(function (x) { return x.pick && (!v || x.id !== v.id); })[0];
    if (own && other) {
      return { id: own.id, label: own.label, within: true, viewId: other.id, viewLabel: other.label,
               viewPhrase: viewPhrase(own, other), pick: other.pick };
    }
    var ids = connectsFor(a);
    for (var i = 0; i < ids.length; i++) {
      var h = homeArea(ids[i]);
      if (h && h.pick && h.id !== a.id) { return { id: h.id, label: h.label, within: false, pick: h.pick }; }
    }
    return null;
  }

  function renderMatch(a, initial, prefs) {
    prefs = prefs || state.matchPrefs || null;
    var src = notHome() ? null : matchSource(a);
    if (state.matchOn) { setMatch(false); }  // undo what the previous area's match added
    state.matchSource = src;
    $("#match-box").hidden = !src;
    if (!src) { return; }
    $("#match-img").src = src.pick.after_url || "";
    $("#match-img").alt = src.within ? "Your " + src.viewPhrase : "Your " + src.label + " design";
    $("#match-title").textContent = !src.within ? "Match my " + src.label
      : src.viewLabel ? "Match my other view: " + src.viewLabel : "Match my " + src.viewPhrase;
    setMatch(prefs ? !!prefs.match : true);
  }

  function setMatch(on) {
    var src = state.matchSource;
    state.matchOn = !!on && !!src;
    $("#match-switch").setAttribute("aria-checked", String(state.matchOn));
    if (!src) { return; }
    $("#match-hint").textContent = !state.matchOn ? (src.within ? "Off: design this view on its own." : "Off: design this area on its own.")
      : src.within ? "Same style, " + (hasPass() ? "plants" : "plant ideas") + ", mulch and path as your " + src.viewPhrase +
        ", so your " + src.label.toLowerCase() + " is one garden."
      : "Same style, " + (hasPass() ? "plants" : "plant ideas") + " and materials as your " + src.label + ", so they look like one garden.";
    var form = $("#design-form");
    if (state.matchOn) {
      if (src.pick.style_key) { setRadio(form, "style", src.pick.style_key); }
      if (hasPass() && window.YVPlants) {
        window.YVPlants.load(true).then(function () {
          if (!state.matchOn || state.matchSource !== src) { return; }
          state.matchAdded = [];
          (src.pick.plants || []).forEach(function (name) {
            var p = window.YVPlants.find(name);
            if (p && state.chosen.length < 8 && !state.chosen.some(function (c) { return c.id === p.id; })) {
              state.chosen.push(p);
              state.matchAdded.push(p.id);
            }
          });
          renderChosen();
          updateMoreSummary();
        });
      }
    } else if (state.matchAdded && state.matchAdded.length) {
      state.chosen = state.chosen.filter(function (c) { return state.matchAdded.indexOf(c.id) < 0; });
      state.matchAdded = [];
      renderChosen();
      updateMoreSummary();
    }
  }

  function renderHome(d) {
    var guest = !!(state.me && state.me.guest);
    var home = state.home;
    var area = d.area_id ? homeArea(d.area_id) : null;
    var view = area ? findView(area, d.view_id || "v1") : null;
    var many = viewsOf(area).length > 1;
    var pickBtn = $("#pick-btn");
    pickBtn.hidden = guest || !view || d.status !== "done";
    var picked = !!(view && view.pick && view.pick.id === d.id);
    var placeName = area ? (many ? area.label + " · " + viewName(area, view) : area.label) : "this area";
    pickBtn.setAttribute("aria-pressed", String(picked));
    pickBtn.textContent = picked ? "★ My pick" : "☆ Make my pick";
    pickBtn.title = picked ? "This is your pick for " + placeName : "Use this version for " + placeName;
    $("#result-meta").textContent = (many && view ? viewName(area, view) + " · " : "") + (state.metaBase || "");
    // Name or rename this view, once the area has more than one (v21.1).
    $("#view-rename").hidden = guest || !many || !view;
    $("#more-rename").hidden = $("#view-rename").hidden;
    if (!$("#view-rename").hidden) {
      var open = $("#view-rename-open");
      open.textContent = view.label ? "Rename this view" : "Name this view";
      $("#more-rename").textContent = open.textContent;
      open.dataset.area = area.id;
      open.dataset.view = view.id;
      open.dataset.label = view.label || "";
    }
    var card = $("#home-card");
    card.hidden = guest || !home || !home.areas.length;
    if (card.hidden) { return; }
    var picks = 0;
    home.areas.forEach(function (a) { viewsOf(a).forEach(function (v) { if (v.pick) { picks += 1; } }); });
    $("#home-count").textContent = home.areas.length + (home.areas.length === 1 ? " area" : " areas") +
      (picks > home.areas.length ? " · " + picks + " views" : "");
    var strip = $("#home-strip");
    strip.textContent = "";
    home.areas.forEach(function (a) {
      var tiles = viewsOf(a).filter(function (v) { return v.pick; });
      if (!tiles.length) { tiles = [null]; }
      tiles.forEach(function (v) {
        var pick = v ? v.pick : null;
        var li = document.createElement("li");
        var link = document.createElement(pick ? "a" : "span");
        link.className = "home-tile" + (a.id === d.area_id && (!v || v.id === (d.view_id || "v1")) ? " current" : "");
        if (pick) { link.href = "#d=" + pick.id; }
        var thumb = document.createElement("span");
        thumb.className = "home-thumb";
        if (pick && pick.after_url) {
          var img = document.createElement("img");
          img.src = pick.after_url; img.alt = "";
          thumb.appendChild(img);
        }
        link.appendChild(thumb);
        var name = document.createElement("span");
        name.className = "home-name";
        name.textContent = (pick ? "★ " : "") + a.label;
        if (v && viewsOf(a).length > 1) {
          var sub = document.createElement("span");
          sub.className = "home-sub";
          sub.textContent = viewName(a, v);
          name.appendChild(sub);
        }
        link.appendChild(name);
        li.appendChild(link);
        strip.appendChild(li);
      });
    });
    // The whole-home plan (Project Pass) once there are two picks to put together.
    var pass = !!(state.me && state.me.pass && state.me.pass.active_until);
    $("#home-plan-link").hidden = picks < 2 || !pass;
    $("#home-plan-pass").hidden = picks < 2 || pass || !passOffer();
    var addView = $("#add-view");
    addView.hidden = !area || viewsOf(area).length >= MAX_VIEWS || d.status !== "done";
    if (!addView.hidden) {
      addView.textContent = "+ Add another view of your " + area.label.toLowerCase();
      addView.title = "For a wide yard: a photo from another spot, designed as part of the same garden";
      addView.dataset.area = area.id;
    }
    var next = NEXT_ORDER.filter(function (k) { return !homeArea(k); })[0];
    var nextBox = $("#next-area");
    nextBox.hidden = !picked || !!home.next_later || !next;
    if (nextBox.hidden) { return; }
    var label = kindLabel(next);
    var connects = area && connectsFor(area).indexOf(next) >= 0;
    $("#next-title").textContent = "Design your " + label.toLowerCase();
    $("#next-text").textContent = connects
      ? "It connects to this one. We'll match these plants and materials so it looks like one garden."
      : "Take a photo of it next. Your style and budget carry over; change them if you like.";
    $("#next-go").textContent = "Design my " + label.toLowerCase();
    $("#next-go").dataset.kind = next;
    if (state.nextShown !== d.id) { state.nextShown = d.id; track("next_area_shown"); }
  }

  function wireHome() {
    $("#area-list").addEventListener("change", function () { onAreaChange(false, null); });
    $("#match-switch").addEventListener("click", function () { setMatch(!state.matchOn); });
    $("#view-list").addEventListener("change", function () { state.nextView = null; onViewChange(); renderAreaSummary(); });
    $$("#connects-row input[name=connectsTo]").forEach(function (r) {
      r.addEventListener("change", function () { renderMatch(chosenArea(), false, null); });
    });
    $("#add-view").addEventListener("click", function () {
      state.nextArea = this.dataset.area;
      state.nextView = "new";
      window.location.hash = "";
      route();
    });
    $("#home-plan-pass").addEventListener("click", function () { window.location.hash = "pass"; });
    wireDelete();
    $("#view-rename-open").addEventListener("click", function () {
      var form = $("#view-rename-form"), show = form.hidden;
      form.hidden = !show;
      this.setAttribute("aria-expanded", String(show));
      setStatus($("#view-rename-status"), "");
      if (show) { $("#view-rename-input").value = this.dataset.label; $("#view-rename-input").focus(); }
    });
    $("#view-rename-cancel").addEventListener("click", function () {
      $("#view-rename-form").hidden = true;
      $("#view-rename-open").setAttribute("aria-expanded", "false");
    });
    $("#view-rename-form").addEventListener("submit", function (event) {
      event.preventDefault();
      var open = $("#view-rename-open"), label = $("#view-rename-input").value.trim(), statusEl = $("#view-rename-status");
      if (label.length < 2) { return setStatus(statusEl, "Please give the view a name, for example \"Left of the driveway\".", "error"); }
      var button = $("button[type=submit]", this);
      button.disabled = true;
      api("/api/home/view", { method: "POST", body: { area: open.dataset.area, view: open.dataset.view, label: label } })
        .then(loadHome).then(function () {
          $("#view-rename-form").hidden = true;
          open.setAttribute("aria-expanded", "false");
          if (state.design) { renderHome(state.design); }
        })
        .catch(function (err) { setStatus(statusEl, err.message, "error"); })
        .then(function () { button.disabled = false; });
    });
    $("#pick-btn").addEventListener("click", function () {
      var d = state.design, button = this;
      if (button.getAttribute("aria-pressed") === "true") { return; }
      button.disabled = true;
      api("/api/home/pick", { method: "POST", body: { designId: d.id } }).then(loadHome).then(function () {
        renderHome(d);
      }).catch(function (err) { $("#variant-hint").textContent = err.message; }).then(function () { button.disabled = false; });
    });
    $("#next-later").addEventListener("click", function () {
      $("#next-area").hidden = true;
      if (state.home) { state.home.next_later = true; }
      api("/api/home/later", { method: "POST" }).catch(function () {});
    });
    $("#next-go").addEventListener("click", function () {
      track("next_area_clicked");
      state.nextArea = this.dataset.kind;
      window.location.hash = "";
      route();
    });
  }

  // ---------- deleting a design (v21.2) ----------
  function wireDelete() {
    $("#delete-open").addEventListener("click", function () {
      var box = $("#delete-confirm"), show = box.hidden, d = state.design;
      box.hidden = !show;
      this.setAttribute("aria-expanded", String(show));
      setStatus($("#delete-status"), "");
      if (!show || !d) { return; }
      var area = d.area_id ? homeArea(d.area_id) : null;
      var view = area ? findView(area, d.view_id || "v1") : null;
      var picked = !!(view && view.pick && view.pick.id === d.id);
      var bits = ["Its images are deleted right away, and you can't undo it."];
      if (d.share) { bits.push("Its share link will stop working."); }
      var place = viewsOf(area).length > 1 ? "this view" : "this area";
      if (picked && view.versions > 1) { bits.push("Your newest other version of " + place + " becomes your pick."); }
      else if (picked) { bits.push("It's your only version of " + place + ", so " + place + " leaves My home."); }
      bits.push("It doesn't give back today's design.");
      $("#delete-detail").textContent = bits.join(" ");
      $("#delete-yes").focus();
    });
    $("#delete-no").addEventListener("click", function () {
      $("#delete-confirm").hidden = true;
      $("#delete-open").setAttribute("aria-expanded", "false");
      $("#delete-open").focus();
    });
    $("#problem-delete-btn").addEventListener("click", function () {
      var id = state.problemId, button = this;
      if (!id) { return; }
      button.disabled = true;
      setStatus($("#problem-status"), "Removing…");
      api("/api/designs/" + id, { method: "DELETE" }).then(function () {
        if (state.me && state.me.designs) {
          state.me.designs = state.me.designs.filter(function (x) { return x.id !== id; });
        }
        state.problemId = null;
        state.flash = "Removed from your designs.";
        window.location.hash = "";
      }).catch(function (err) {
        setStatus($("#problem-status"), err.message, "error");
      }).then(function () { button.disabled = false; });
    });
    $("#delete-yes").addEventListener("click", function () {
      var d = state.design, button = this;
      if (!d) { return; }
      button.disabled = true;
      setStatus($("#delete-status"), "Deleting…");
      api("/api/designs/" + d.id, { method: "DELETE" }).then(function (r) {
        if (state.me && state.me.designs) {
          state.me.designs = state.me.designs.filter(function (x) { return x.id !== d.id; });
        }
        state.design = null;
        if (r.next) {
          state.flash = "Design deleted. " + (r.new_pick ? "This is now your pick" : "Here's your pick") + " for " +
            (d.prefs.labels.area || "this area").toLowerCase() + ".";
          window.location.hash = "d=" + r.next;
        } else {
          state.flash = "Design deleted.";
          window.location.hash = "";
        }
      }).catch(function (err) {
        setStatus($("#delete-status"), err.message, "error");
      }).then(function () { button.disabled = false; });
    });
  }

  // ---------- choose your own plants (Project Pass, ADR-0019) ----------
  function hasPass() {
    var me = state.me;
    return !!(me && !me.guest && me.pass && me.pass.active_until);
  }

  function formPrefs() {
    var form = $("#design-form");
    var checked = function (name) { return $$("input[name=" + name + "]:checked", form).map(function (c) { return c.value; }); };
    var sun = $("input[name=sun]:checked", form);
    return { sun: sun ? sun.value : "not_sure", avoid: checked("avoid"), uses: checked("uses") };
  }

  function checkPlant(name) {
    return api("/api/plants/check", { method: "POST", body: { name: name } });
  }

  function renderPickPlants() {
    var box = $("#pick-plants");
    if (!box || !state.me) { return; }
    var open = hasPass();
    box.hidden = false;
    $("#pp-locked").hidden = open;
    $("#pp-open").hidden = !open;
    var offer = passOffer();
    if (!open && offer) { $(".pp-price", box).textContent = offer.price; }
    $("#pp-unlock").hidden = !open && !offer && !state.me.guest;
    if (open && !state.picker) {
      window.YVPlants.load(true);
      state.picker = window.YVPlants.picker($("#pp-picker"), {
        filters: true,
        check: checkPlant,
        prefs: formPrefs,
        skip: function () { var s = {}; state.chosen.forEach(function (p) { s[p.id] = true; }); return s; },
        onPick: function (plant) {
          if (state.chosen.length >= 8) { $("#pp-count").textContent = "You can choose up to 8 plants. Remove one to add another."; return; }
          state.chosen.push(plant);
          renderChosen();
        }
      });
    }
    renderChosen();
  }

  function renderChosen() {
    var list = $("#pp-chosen");
    if (!list) { return; }
    list.textContent = "";
    var prefs = formPrefs();
    state.chosen.forEach(function (plant, i) {
      var li = document.createElement("li");
      var chip = document.createElement("span");
      chip.className = "pp-chip";
      chip.appendChild(document.createTextNode(plant.name));
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "pp-remove";
      remove.setAttribute("aria-label", "Remove " + plant.name);
      remove.textContent = "×";
      remove.addEventListener("click", function () {
        state.chosen.splice(i, 1);
        renderChosen();
        $("#pp-count").textContent = plant.name + " removed. " + $("#pp-count").textContent;
        if (state.picker) { state.picker.input.focus(); }
      });
      chip.appendChild(remove);
      li.appendChild(chip);
      var warn = window.YVPlants.warnings(plant, prefs);
      if (warn.length) {
        var w = document.createElement("span");
        w.className = "pp-chip-warn";
        w.textContent = warn.join(" ");
        li.appendChild(w);
      }
      list.appendChild(li);
    });
    $("#pp-count").textContent = state.chosen.length ? "Your plants: " + state.chosen.length + " of 8" : "No plants chosen yet: we'll pick them for you.";
  }

  function refreshQuota() {
    var me = state.me;
    var pass = refreshPass();
    var left = me.designs_left_today;
    $("#guest-note").hidden = !me.guest;
    $("#guest-terms").hidden = !me.guest;
    var note = me.guest ? guestQuotaNote(me) : left > 0
      ? "You can create " + left + " more design" + (left === 1 ? "" : "s") + " today."
      : (pass.active_until ? "You've used today's designs. Come back tomorrow for more."
        : "You've used today's free designs. Come back tomorrow" + (passOffer() ? ", or get the Project Pass below." : " for more."));
    $("#quota-note").textContent = note;
    $("#paused-note").hidden = me.designs_enabled !== false;
    var blocked = me.designs_left_today <= 0 || me.designs_enabled === false;
    $("#step-photo input[type=file]").disabled = blocked;
    $("#design-form button[type=submit]").disabled = blocked;
    renderSubmitNote();
  }

  function guestQuotaNote(me) {
    if (me.designs_left_today > 0) { return "Your first design is free. No email needed."; }
    if (me.guest_pool_full && !(me.designs || []).length) {
      return "Today's free trial designs are all taken. Sign in with your email to design now, or come back tomorrow.";
    }
    return "That's today's free trial design. Save it with your email to get " +
      Math.max(0, (me.signed_in_daily_limit || 3) - (me.daily_limit || 1)) + " more today.";
  }

  function showNew(reset) {
    if (reset) { resetPhoto(); state.editView = null; state.editArea = null; state.formEdit = null; }
    refreshQuota();
    renderHistory(state.me.designs || []);
    showStyleNote();
    showView("new");
  }

  // Coming from the sample yard or the home page with a style (v28.9).
  function showStyleNote() {
    var radio = state.startStyle && $('#design-form input[name=style][value="' + state.startStyle + '"]');
    var name = radio && $("strong", radio.closest("label"));
    $("#style-note").hidden = !name;
    if (name) { $("#style-note").textContent = "Your " + name.textContent + " design starts here. Add a photo of your yard to see it in this style."; }
  }

  // The list came with the page, so a design made since then wasn't in it (v29.1).
  function labelOfArea() { var a = chosenArea(); return a && a.label ? a.label : "Yard"; }
  function rememberDesign(d) {
    var list = state.me && state.me.designs;
    if (!list || !d || !d.id) { return; }
    var labels = (d.prefs && d.prefs.labels) || {}, old = list.filter(function (x) { return x.id === d.id; })[0];
    var item = old || { id: d.id };
    item.status = d.status;
    item.created_at = d.created_at || item.created_at || Math.floor(Date.now() / 1000);
    item.style = labels.style || item.style;
    item.area = labels.area || item.area;
    item.thumb = d.after_url || item.thumb;
    if (d.estimate && d.estimate.low) { item.cost = [d.estimate.low, d.estimate.high]; }
    if (!old) { list.unshift(item); }
  }

  function renderHistory(designs) {
    var list = $(".history-list");
    list.innerHTML = "";
    designs.forEach(function (d) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = "#d=" + d.id;
      if (d.thumb) {
        var img = document.createElement("img");
        img.src = d.thumb; img.alt = ""; img.loading = "lazy"; img.width = 96; img.height = 72;
        a.appendChild(img);
      }
      var text = document.createElement("span"), more = document.createElement("small"), made = new Date(d.created_at * 1000);
      text.textContent = (d.area || "Yard") + " · " + (d.style || "");
      more.textContent = made.toLocaleDateString() + ", " + made.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) +
        (d.cost ? " · " + money(d.cost[0]) + "–" + money(d.cost[1]) + (d.measured ? ", measured" : "") : "");
      text.appendChild(more);
      if (d.mapped) { var tag = document.createElement("small"); tag.className = "has-map"; tag.textContent = "Planting map ready"; text.appendChild(tag); }
      a.appendChild(text);
      li.appendChild(a);
      var s = document.createElement("span");
      s.className = "status status-" + d.status;
      s.textContent = { done: "Ready", queued: "Working", processing: "Working", rejected: "Photo problem", failed: "Failed" }[d.status] || d.status;
      li.appendChild(s);
      list.appendChild(li);
    });
    $("#history").hidden = designs.length === 0;
  }

  // ---------- step 1: photo ----------
  function resetPhoto() {
    state.photo = null; state.check = null; state.blob = null; state.anyway = false;
    $(".photo-row").hidden = true;
    $("#cover-tool").hidden = true;
    $("#design-form").hidden = true;
    $("#step-area").hidden = true;
    $("#step-plants").hidden = true;
    state.suggestion = null; state.suggestionFor = null; state.replace = {};
    state.formReady = false;
    $(".file-name").textContent = "No photo chosen";
    $("#step-photo input[type=file]").value = "";
    setStatus($("#photo-status"), "");
  }

  function decode(file) {
    if (window.createImageBitmap) {
      return createImageBitmap(file, { imageOrientation: "from-image" }).catch(function () { return decodeWithImg(file); });
    }
    return decodeWithImg(file);
  }

  function decodeWithImg(file) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.onload = function () { resolve(img); };
      img.onerror = function () { reject(new Error("decode")); };
      img.src = URL.createObjectURL(file);
    });
  }

  // Resize, crop extreme panoramas and re-encode as JPEG. Re-encoding through a
  // canvas drops EXIF data (including GPS) before the photo leaves the device.
  function preparePhoto(file) {
    return decode(file).then(function (img) {
      var w = img.width, h = img.height;
      if (Math.min(w, h) < MIN_SIDE) { throw new Error("That photo is too small. Please use a larger photo."); }
      var sx = 0, sy = 0, sw = w, sh = h;
      if (w / h > MAX_ASPECT) { sw = Math.round(h * MAX_ASPECT); sx = Math.round((w - sw) / 2); }
      if (h / w > MAX_ASPECT) { sh = Math.round(w * MAX_ASPECT); sy = Math.round((h - sh) / 2); }
      var scale = Math.min(1, MAX_SIDE / Math.max(sw, sh));
      var canvas = document.createElement("canvas");
      // v25: keep the photo's own shape. Rounding each side to a multiple of 64 (an old image model's
      // rule) stretched a 16:9 phone photo by almost 4%.
      canvas.width = Math.round(sw * scale);
      canvas.height = Math.round(sh * scale);
      canvas.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
      return { canvas: canvas, portrait: h > w, warnings: localChecks(canvas) };
    }).catch(function (err) {
      if (err && err.message && err.message.indexOf("photo") >= 0) { throw err; }
      throw new Error("We couldn't open that photo. Please use a JPEG or PNG. On an iPhone, choose the photo " +
        "from Safari, or set Settings › Camera › Formats to Most Compatible.");
    });
  }

  function toBlob(canvas) {
    return new Promise(function (resolve, reject) {
      canvas.toBlob(function (blob) { if (blob) { resolve(blob); } else { reject(new Error("encode")); } }, "image/jpeg", 0.88);
    });
  }

  // Free checks in the browser: brightness and sharpness on a small grayscale copy.
  function localChecks(canvas) {
    var size = 256;
    var c = document.createElement("canvas");
    c.width = size; c.height = Math.round(size * canvas.height / canvas.width);
    var ctx = c.getContext("2d");
    ctx.drawImage(canvas, 0, 0, c.width, c.height);
    var data = ctx.getImageData(0, 0, c.width, c.height).data;
    var gray = new Float32Array(c.width * c.height), sum = 0;
    for (var i = 0, j = 0; i < data.length; i += 4, j++) {
      gray[j] = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      sum += gray[j];
    }
    var mean = sum / gray.length;
    // Variance of the Laplacian: low means few sharp edges (blur).
    var lapSum = 0, lapSq = 0, n = 0, W = c.width;
    for (var y = 1; y < c.height - 1; y++) {
      for (var x = 1; x < W - 1; x++) {
        var k = y * W + x;
        var lap = gray[k - W] + gray[k + W] + gray[k - 1] + gray[k + 1] - 4 * gray[k];
        lapSum += lap; lapSq += lap * lap; n++;
      }
    }
    var variance = lapSq / n - Math.pow(lapSum / n, 2);
    var warnings = [];
    if (mean < 70) { warnings.push("The photo looks dark. A daytime photo gives better results."); }
    if (variance < 40) { warnings.push("The photo looks blurry. Hold the phone steady or tap to focus."); }
    return warnings;
  }

  function onPhotoChosen(file) {
    var statusEl = $("#photo-status");
    state.anyway = false;
    $(".file-name").textContent = file.name;
    $("#design-form").hidden = $("#step-area").hidden = true;
    setStatus(statusEl, "Preparing your photo…");
    preparePhoto(file).then(function (prepared) {
      state.canvas = prepared.canvas;
      state.localWarnings = prepared.warnings.concat(prepared.portrait ?
        ["Tip: a sideways (landscape) photo usually shows more of the yard."] : []);
      return toBlob(prepared.canvas);
    }).then(function (blob) {
      uploadAndCheck(blob);
    }).catch(function (err) { setStatus(statusEl, err.message, "error"); });
  }

  function uploadAndCheck(blob, replaces) {
    var statusEl = $("#photo-status");
    state.blob = blob;
    $(".photo-row").hidden = false;
    $(".preview").src = URL.createObjectURL(blob);
    showCheck({ verdict: "checking" });
    setStatus(statusEl, "");
    api("/api/uploads", { method: "POST", body: { agree: true } }).then(function (target) {
      var data = new FormData();
      Object.keys(target.fields).forEach(function (k) { data.append(k, target.fields[k]); });
      data.append("file", blob, "yard.jpg");
      return fetch(target.url, { method: "POST", body: data }).then(function (response) {
        if (!response.ok) { throw new Error("The photo upload failed. Please try again."); }
        return api("/api/photos/check", { method: "POST", body: { key: target.key, replaces: replaces || "" } });
      });
    }).then(checked).catch(function (err) {
      showCheck({ verdict: "error" });
      setStatus(statusEl, err.message, "error");
    });
  }

  function checked(result) {
    state.check = result;
    state.photo = result.photoId || null;
    if (state.me.guest) { state.me.guest_started = true; }
    showCheck(result);
    var usable = result.verdict === "ok" || result.verdict === "warn" || (result.verdict === "ask" && state.anyway);
    if (usable && !(result.privacy || []).length) { nextStep(result); }
  }
  function nextStep(result) {
    if (!result.needs_area) { openQuick(result); return; }
    state.formReady = false;
    state.replace = {};
    openArea(result, null, null);
  }

  // ADR-0070: the photo shows ground we could plant, but not a home's yard. Nothing is made until they say so.
  function wireAsk() {
    $("#ask-go").addEventListener("click", function () {
      if (!state.check || !state.photo) { return; }
      state.anyway = true;
      checked(state.check);
    });
    $("#ask-other").addEventListener("click", function () { $("#step-photo input[type=file]").click(); });
  }


  var PRIVACY_WORDS = { people: "people", house_number: "a house number", license_plate: "a license plate" };

  function showCheck(result) {
    var panel = $(".check-panel");
    var status = $(".check-status", panel);
    var warnings = (state.localWarnings || []).concat(result.warnings || []);
    $(".check-summary", panel).textContent = result.summary || "";
    $(".check-tip", panel).textContent = result.tip || "";
    var list = $(".check-warnings", panel);
    list.innerHTML = "";
    $(".privacy-box", panel).hidden = true;
    $("#ask-box").hidden = true;
    if (result.verdict === "checking") {
      status.className = "check-status checking";
      status.textContent = "Checking your photo…";
      $(".check-tip", panel).textContent = "";
      return;
    }
    if (result.verdict === "error") { status.textContent = ""; return; }
    if (result.verdict === "reject") {
      status.className = "check-status bad";
      status.textContent = result.message || "We can't use this photo.";
      $("#design-form").hidden = true;
      return;
    }
    if (result.verdict === "ask" && !state.anyway) {
      status.className = "check-status bad";
      status.textContent = !result.needs_area ? "This doesn't look like a home yard."
        : result.not_home ? "This doesn't look like a home yard, and we see little ground to plant." : "We see only a little ground to plant in this photo.";
      $("#ask-how").hidden = !result.needs_area;
      $("#ask-go").textContent = result.needs_area ? "Highlight the area" : "Continue anyway";
      $(".check-tip", panel).textContent = "";
      var left = state.me ? state.me.designs_left_today : 0;
      $("#ask-cost").textContent = state.me && state.me.guest ? "your free design" : left > 0 ? "1 of today's " + left + " designs" : "one of your designs";
      $("#ask-box").hidden = false;
      $("#design-form").hidden = true;
      $("#step-area").hidden = true;
      return;
    }
    if (result.needs_area) { warnings.unshift("Only the area you highlight changes. The design may not look right."); }
    else if (result.not_home) { warnings.unshift("This doesn't look like a home yard, so the design may not look right."); }
    status.className = "check-status good";
    status.textContent = warnings.length ? "✓ We can use this photo, with a few notes:" : result.tip ? "✓ We can use this photo." : "✓ Your photo looks great.";
    warnings.forEach(function (w) {
      var li = document.createElement("li");
      li.textContent = w;
      list.appendChild(li);
    });
    var privacy = result.privacy || [];
    if (privacy.length) {
      var words = privacy.map(function (p) { return PRIVACY_WORDS[p]; });
      var text = words.length > 1 ? words.slice(0, -1).join(", ") + " and " + words[words.length - 1] : words[0];
      $(".privacy-text", panel).textContent = "we noticed " + text + " in it.";
      $(".privacy-box", panel).hidden = false;
    }
  }

  // ---------- cover-up tool ----------
  var cover = { rects: [], drag: null, scale: 1 };

  function openCover() {
    var canvas = $("#cover-canvas");
    var src = state.canvas;
    canvas.width = src.width; canvas.height = src.height;
    cover.rects = [];
    drawCover();
    $("#cover-tool").hidden = false;
    $("#cover-tool").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function pixelate(ctx, source, r) {
    var block = Math.max(8, Math.round(Math.max(r.w, r.h) / 12));
    var tiny = document.createElement("canvas");
    tiny.width = Math.max(1, Math.round(r.w / block));
    tiny.height = Math.max(1, Math.round(r.h / block));
    tiny.getContext("2d").drawImage(source, r.x, r.y, r.w, r.h, 0, 0, tiny.width, tiny.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(tiny, 0, 0, tiny.width, tiny.height, r.x, r.y, r.w, r.h);
    ctx.imageSmoothingEnabled = true;
  }

  function drawCover() {
    var canvas = $("#cover-canvas");
    var ctx = canvas.getContext("2d");
    ctx.drawImage(state.canvas, 0, 0);
    cover.rects.forEach(function (r) { pixelate(ctx, state.canvas, r); });
    // Outline covered areas in the editor only (not in the uploaded photo).
    ctx.strokeStyle = "#b8683f"; ctx.lineWidth = Math.max(2, canvas.width / 400);
    cover.rects.forEach(function (r) { ctx.strokeRect(r.x, r.y, r.w, r.h); });
    if (cover.drag) {
      var d = normal(cover.drag);
      ctx.strokeStyle = "#fff"; ctx.lineWidth = Math.max(2, canvas.width / 300);
      ctx.setLineDash([10, 6]); ctx.strokeRect(d.x, d.y, d.w, d.h); ctx.setLineDash([]);
    }
  }

  function normal(d) {
    return { x: Math.min(d.x0, d.x1), y: Math.min(d.y0, d.y1), w: Math.abs(d.x1 - d.x0), h: Math.abs(d.y1 - d.y0) };
  }

  function canvasPoint(event) {
    var canvas = $("#cover-canvas");
    var rect = canvas.getBoundingClientRect();
    return { x: (event.clientX - rect.left) * canvas.width / rect.width, y: (event.clientY - rect.top) * canvas.height / rect.height };
  }

  function wireCover() {
    var canvas = $("#cover-canvas");
    canvas.addEventListener("pointerdown", function (e) {
      var p = canvasPoint(e);
      cover.drag = { x0: p.x, y0: p.y, x1: p.x, y1: p.y };
      canvas.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    canvas.addEventListener("pointermove", function (e) {
      if (!cover.drag) { return; }
      var p = canvasPoint(e);
      cover.drag.x1 = p.x; cover.drag.y1 = p.y;
      drawCover();
    });
    canvas.addEventListener("pointerup", function () {
      if (!cover.drag) { return; }
      var r = normal(cover.drag);
      cover.drag = null;
      if (r.w > 6 && r.h > 6) { cover.rects.push(r); }
      drawCover();
    });
    $("#cover-undo").addEventListener("click", function () { cover.rects.pop(); drawCover(); });
    $("#cover-cancel").addEventListener("click", function () { $("#cover-tool").hidden = true; });
    $("#cover-done").addEventListener("click", function () {
      if (!cover.rects.length) { $("#cover-tool").hidden = true; return; }
      var out = document.createElement("canvas");
      out.width = state.canvas.width; out.height = state.canvas.height;
      var ctx = out.getContext("2d");
      ctx.drawImage(state.canvas, 0, 0);
      cover.rects.forEach(function (r) { pixelate(ctx, state.canvas, r); });
      state.canvas = out;
      $("#cover-tool").hidden = true;
      var replaced = state.photo;
      toBlob(out).then(function (blob) { uploadAndCheck(blob, replaced); });
    });
    $("#open-cover").addEventListener("click", openCover);
    $("#privacy-ok").addEventListener("click", function () {
      $(".privacy-box").hidden = true;
      nextStep(state.check);
    });
  }

  // ---------- step 2: mark the area to redesign (ADR-0018) ----------
  // The mask lives on an offscreen canvas at the photo's shape (long side at
  // most 1024 px): opaque = redesign. The visible canvas shows it tinted green.
  var areaTool = (function () {
    var tool = { ready: false, mode: "paint", size: 3, undo: [], drawing: false, last: null, cursor: null };
    var view, vctx, mask, mctx, tint, tctx;
    var SIZES = [0.012, 0.022, 0.035, 0.055, 0.085];
    var GREEN = "rgba(52, 168, 103, 0.45)";

    function setup(width, height) {
      var scale = Math.min(1, 1024 / Math.max(width, height));
      mask = mask || document.createElement("canvas");
      mask.width = Math.max(1, Math.round(width * scale));
      mask.height = Math.max(1, Math.round(height * scale));
      mctx = mask.getContext("2d");
      mctx.clearRect(0, 0, mask.width, mask.height);
      tint = tint || document.createElement("canvas");
      tint.width = mask.width; tint.height = mask.height;
      tctx = tint.getContext("2d");
      tool.undo = [];
      tool.ready = true;
      resize();
    }

    function resize() {
      if (!tool.ready) { return; }
      var box = view.getBoundingClientRect();
      var ratio = window.devicePixelRatio || 1;
      view.width = Math.max(1, Math.round(box.width * ratio));
      view.height = Math.max(1, Math.round(box.height * ratio));
      draw();
    }

    function draw() {
      if (!tool.ready) { return; }
      tctx.globalCompositeOperation = "source-over";
      tctx.clearRect(0, 0, tint.width, tint.height);
      tctx.drawImage(mask, 0, 0);
      tctx.globalCompositeOperation = "source-in";
      tctx.fillStyle = GREEN;
      tctx.fillRect(0, 0, tint.width, tint.height);
      vctx.clearRect(0, 0, view.width, view.height);
      vctx.drawImage(tint, 0, 0, view.width, view.height);
      // Plants: yellow = being replaced, white dashed = kept (protected).
      [[tool.keptOutlines, "#ffffff", true], [tool.outlines, "#F2C14E", false]].forEach(function (set) {
        (set[0] || []).forEach(function (pts) {
          if (pts.length < 3) { return; }
          vctx.beginPath();
          pts.forEach(function (pt, i) {
            var x = pt[0] / 1000 * view.width, y = pt[1] / 1000 * view.height;
            if (i) { vctx.lineTo(x, y); } else { vctx.moveTo(x, y); }
          });
          vctx.closePath();
          var w = Math.max(2, view.width / 300);
          vctx.lineWidth = w;
          vctx.setLineDash(set[2] ? [w * 4, w * 3] : []);
          vctx.strokeStyle = set[1];
          vctx.stroke();
        });
      });
      vctx.setLineDash([]);
      if (tool.cursor) {
        var r = radius() * view.width / mask.width;
        vctx.beginPath();
        vctx.arc(tool.cursor.x * view.width, tool.cursor.y * view.height, r, 0, Math.PI * 2);
        vctx.lineWidth = 3; vctx.strokeStyle = "#ffffff"; vctx.stroke();
        vctx.lineWidth = 1.5; vctx.strokeStyle = "#15231B"; vctx.stroke();
      }
    }

    function radius() { return SIZES[tool.size - 1] * Math.max(mask.width, mask.height); }

    function point(event) {
      var box = view.getBoundingClientRect();
      return { x: Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)),
               y: Math.min(1, Math.max(0, (event.clientY - box.top) / box.height)) };
    }

    function snapshot() {
      tool.undo.push(mctx.getImageData(0, 0, mask.width, mask.height));
      if (tool.undo.length > 12) { tool.undo.shift(); }
    }

    function stroke(from, to) {
      mctx.globalCompositeOperation = tool.mode === "erase" ? "destination-out" : "source-over";
      mctx.strokeStyle = "#ffffff"; mctx.fillStyle = "#ffffff";
      mctx.lineCap = "round"; mctx.lineJoin = "round";
      mctx.lineWidth = radius() * 2;
      mctx.beginPath();
      mctx.moveTo(from.x * mask.width, from.y * mask.height);
      mctx.lineTo(to.x * mask.width + 0.01, to.y * mask.height);
      mctx.stroke();
      mctx.globalCompositeOperation = "source-over";
    }

    function fillPolygons(areas, erase) {
      mctx.globalCompositeOperation = erase ? "destination-out" : "source-over";
      mctx.fillStyle = "#ffffff";
      (areas || []).forEach(function (a) {
        var pts = a.points || [];
        if (pts.length < 3) { return; }
        mctx.beginPath();
        pts.forEach(function (p, i) {
          var x = p[0] / 1000 * mask.width, y = p[1] / 1000 * mask.height;
          if (i) { mctx.lineTo(x, y); } else { mctx.moveTo(x, y); }
        });
        mctx.closePath();
        mctx.fill();
      });
      mctx.globalCompositeOperation = "source-over";
      draw();
    }

    function coverage() {
      if (!tool.ready) { return 0; }
      var data = mctx.getImageData(0, 0, mask.width, mask.height).data, on = 0, n = 0;
      for (var i = 3; i < data.length; i += 16) { n++; if (data[i] > 127) { on++; } }
      return n ? on / n : 0;
    }

    function exportMask() { return mask.toDataURL("image/png"); }

    function loadMaskUrl(url) {
      return new Promise(function (resolve) {
        var img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = function () {
          // The saved view is a see-through green PNG: any visible pixel was marked.
          var tmp = document.createElement("canvas");
          tmp.width = mask.width; tmp.height = mask.height;
          var t = tmp.getContext("2d");
          t.drawImage(img, 0, 0, mask.width, mask.height);
          var px = t.getImageData(0, 0, mask.width, mask.height);
          for (var i = 3; i < px.data.length; i += 4) {
            var on = px.data[i] > 20;
            px.data[i - 3] = 255; px.data[i - 2] = 255; px.data[i - 1] = 255; px.data[i] = on ? 255 : 0;
          }
          mctx.putImageData(px, 0, 0);
          draw();
          resolve(true);
        };
        img.onerror = function () { resolve(false); };
        img.src = url;
      });
    }

    function wire() {
      view = $("#area-canvas");
      vctx = view.getContext("2d");
      view.addEventListener("pointerdown", function (event) {
        if (!tool.ready) { return; }
        event.preventDefault();
        view.setPointerCapture(event.pointerId);
        snapshot();
        tool.drawing = true;
        tool.last = point(event);
        stroke(tool.last, tool.last);
        tool.cursor = tool.last;
        draw();
      });
      view.addEventListener("pointermove", function (event) {
        if (!tool.ready) { return; }
        var p = point(event);
        if (tool.drawing) { stroke(tool.last, p); tool.last = p; }
        tool.cursor = event.pointerType === "mouse" || tool.drawing ? p : null;
        draw();
      });
      function end() {
        if (tool.drawing) { tool.drawing = false; updateStatus(); }
        tool.cursor = null;
        draw();
      }
      view.addEventListener("pointerup", end);
      view.addEventListener("pointercancel", end);
      view.addEventListener("pointerleave", function () { if (!tool.drawing) { tool.cursor = null; draw(); } });
      $$(".area-tool").forEach(function (b) {
        b.addEventListener("click", function () {
          tool.mode = b.getAttribute("data-tool");
          $$(".area-tool").forEach(function (o) { o.setAttribute("aria-pressed", o === b ? "true" : "false"); });
          badge();
        });
      });
      $("#area-size").addEventListener("input", function () { tool.size = parseInt(this.value, 10) || 3; });
      $("#area-undo").addEventListener("click", function () {
        var last = tool.undo.pop();
        if (last) { mctx.putImageData(last, 0, 0); draw(); updateStatus(); }
      });
      window.addEventListener("resize", resize);
    }

    function badge() {
      var b = $("#area-badge");
      b.hidden = !tool.ready;
      b.textContent = tool.mode === "erase" ? "Erasing" : "Painting";
    }

    tool.setup = setup; tool.resize = resize; tool.fillPolygons = fillPolygons; tool.coverage = coverage;
    tool.exportMask = exportMask; tool.loadMaskUrl = loadMaskUrl; tool.wire = wire; tool.badge = badge;
    tool.snapshot = function () { if (tool.ready) { snapshot(); } };
    tool.reset = function () { tool.ready = false; tool.undo = []; };
    return tool;
  })();

  function updateStatus() {
    var covered = areaTool.coverage();
    var status = $("#area-status");
    if (covered < 0.005) {
      status.textContent = needsArea() ? "Nothing highlighted yet. Paint with your finger or mouse." : "Nothing marked yet. Paint the areas to redesign, or let us mark them.";
    } else {
      status.textContent = "Marked " + Math.max(1, Math.round(covered * 100)) + "% of the photo. Paint or erase to adjust.";
    }
  }

  // The suggestion (areas and plants) is fetched once per photo; the server keeps it too.
  // One request per photo, shared by everyone who asks while it's on its way (v23).
  function loadSuggestion(photoId) {
    // An answer without any area isn't kept: after one failure the button never asked again.
    if (state.suggestion && state.suggestionFor === photoId && state.suggestion.areas.length) { return Promise.resolve(state.suggestion); }
    if (state.suggestionPending && state.pendingFor === photoId) { return state.suggestionPending; }
    state.pendingFor = photoId;
    state.suggestionPending = api("/api/photos/" + photoId + "/area", { method: "POST", body: {} }).then(function (result) {
      return { areas: result.areas || [], plants: result.plants || [], sqft: result.sqft || null, message: result.message || "" };
    }).catch(function () {
      return { areas: [], plants: [], message: "We couldn't mark it automatically. Please paint the areas you want redesigned." };
    }).then(function (sug) {
      if (state.pendingFor === photoId) { state.suggestionPending = null; state.pendingFor = null; }
      if (state.photo === photoId) { state.suggestion = sug; state.suggestionFor = photoId; }
      return sug;
    });
    return state.suggestionPending;
  }

  function plantsBy(choice) {
    var plants = (state.suggestion && state.suggestion.plants) || [];
    return plants.filter(function (pl) { return !!state.replace[pl.id] === (choice === "replace"); });
  }

  function suggestArea() {
    var button = $("#area-auto"), status = $("#area-status");
    button.disabled = true;
    status.textContent = "Marking the lawn and beds…";
    return loadSuggestion(state.photo).then(function (sug) {
      areaTool.snapshot();
      if (sug.areas.length) { areaTool.fillPolygons(sug.areas); }
      areaTool.fillPolygons(plantsBy("replace"));
      areaTool.fillPolygons(plantsBy("keep"), true);
      updateStatus();
      if (sug.areas.length) { status.textContent += " We marked the lawn and beds; check the edges."; }
      else { status.textContent = sug.message || "Please paint the areas you want redesigned."; }
    }).then(function () { button.disabled = false; });
  }

  // ---------- step 2: keep or replace the plants we found ----------
  function openPlants(check, prefs, maskUrl) {
    var step = $("#step-plants");
    state.areaCheck = check;
    state.areaPrefs = prefs;
    state.areaMaskUrl = maskUrl || null;
    $("#design-form").hidden = true;
    $("#step-area").hidden = true;
    step.hidden = true;
    var fromForm = state.formReady;
    $("#plants-next").textContent = fromForm && state.quickTarget === "plants" ? "Done: back to my choices" : "Continue";
    loadSuggestion(state.photo).then(function (sug) {
      if (!fromForm) {
        state.replace = {};
        var labels = state.editReplaceLabels || [];
        sug.plants.forEach(function (pl) { if (labels.indexOf(pl.label) >= 0) { state.replace[pl.id] = true; } });
        state.editReplaceLabels = null;
      }
      if (!sug.plants.length) {
        if (fromForm && state.quickTarget === "plants") { backToForm("We didn't find any plants to replace in this photo."); return; }
        openArea(check, prefs, maskUrl);
        return;
      }
      $("#plants-photo").src = check.photoUrl || $(".preview").src;
      renderPlants();
      step.hidden = false;
      step.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  function renderPlants() {
    var plants = state.suggestion.plants;
    var svg = $("#plants-svg"), list = $("#plant-list");
    var ns = "http://www.w3.org/2000/svg";
    svg.innerHTML = ""; list.innerHTML = "";
    plants.forEach(function (pl, i) {
      var replace = !!state.replace[pl.id];
      var poly = document.createElementNS(ns, "polygon");
      poly.setAttribute("points", pl.points.map(function (pt) { return pt[0] + "," + pt[1]; }).join(" "));
      poly.setAttribute("fill", replace ? "rgba(242,193,78,0.35)" : "rgba(255,255,255,0.08)");
      poly.setAttribute("stroke", replace ? "#F2C14E" : "#ffffff");
      poly.setAttribute("stroke-width", "3");
      poly.setAttribute("vector-effect", "non-scaling-stroke");
      if (!replace) { poly.setAttribute("stroke-dasharray", "8 6"); }
      svg.appendChild(poly);

      var li = document.createElement("li");
      li.className = "plant-row" + (replace ? " replace" : "");
      var n = document.createElement("span"); n.className = "plant-num"; n.textContent = String(i + 1);
      var name = document.createElement("span"); name.className = "plant-name"; name.textContent = pl.label;
      var seg = document.createElement("div"); seg.className = "plant-seg"; seg.setAttribute("role", "group");
      seg.setAttribute("aria-label", "Keep or replace " + pl.label);
      ["keep", "replace"].forEach(function (choice) {
        var b = document.createElement("button");
        b.type = "button"; b.setAttribute("data-choice", choice);
        b.textContent = choice === "keep" ? "Keep" : "Replace";
        b.setAttribute("aria-pressed", String((choice === "replace") === replace));
        b.addEventListener("click", function () {
          if (choice === "replace") { state.replace[pl.id] = true; } else { delete state.replace[pl.id]; }
          renderPlants();
          var again = $$(".plant-row")[i];
          if (again) { $("button[data-choice=" + choice + "]", again).focus(); }
        });
        seg.appendChild(b);
      });
      li.appendChild(n); li.appendChild(name); li.appendChild(seg);
      list.appendChild(li);
    });
    renderPlantTags(plants);
    syncKeep();
    $("#plant-note").hidden = plantsBy("replace").length === 0;
  }

  // Numbers on the photo, as HTML so they stay round whatever the photo's shape.
  function renderPlantTags(plants) {
    var wrap = $(".plants-wrap");
    $$(".plant-tag", wrap).forEach(function (el) { el.remove(); });
    plants.forEach(function (pl, i) {
      var cx = 0, top = 1000;
      pl.points.forEach(function (pt) { cx += pt[0]; top = Math.min(top, pt[1]); });
      var tag = document.createElement("span");
      tag.className = "plant-tag" + (state.replace[pl.id] ? " replace" : "");
      tag.textContent = String(i + 1);
      tag.style.left = (cx / pl.points.length / 10) + "%";
      tag.style.top = Math.max(3, top / 10) + "%";
      tag.setAttribute("aria-hidden", "true");
      wrap.appendChild(tag);
    });
  }

  // ---------- step 3: what should change ----------
  function areaRoute() {
    var checked = $("input[name=route]:checked");
    return checked ? checked.value : "mark";
  }

  function tipsHidden() {
    try { return window.localStorage.getItem("yv_area_tips_hidden") === "1"; } catch (e) { return false; }
  }

  function showTips(force) {
    if (!force && (tipsHidden() || state.tipsShown)) { return; }
    state.tipsShown = true;
    $("#area-tips-hide").checked = tipsHidden();
    $("#area-tips").hidden = false;
    $("#area-tips-ok").focus();
  }

  function applyRoute() {
    var mark = areaRoute() === "mark";
    $("#area-mark").hidden = !mark;
    if (mark) {
      areaTool.resize();
      if (!needsArea()) { showTips(false); }
    }
  }

  function openArea(check, prefs, maskUrl) {
    var step = $("#step-area");
    var photo = $("#area-photo");
    areaTool.reset();
    $("#design-form").hidden = true;
    step.hidden = false;
    state.areaCheck = check;
    state.areaPrefs = prefs;
    var wanted = state.editRoute || "mark", only = needsArea();
    if (only) { wanted = "mark"; }
    state.editRoute = null;
    $("#step-area .route-choice").hidden = $("#area-help").hidden = $("#area-legend").hidden = $("#area-kept").hidden = $("#area-auto").hidden = only;
    $("#area-kicker").textContent = only ? "Before your choices" : "Optional · from More choices";
    $("#area-title").textContent = only ? "Highlight the area" : "What should change?";
    $("#area-intro").textContent = only ? "Paint over the ground where you want plants, even if it's paved now. Everything you don't paint stays exactly as in your photo."
      : "Paint over the lawn and beds you want changed.";
    $("#area-next").textContent = only && !state.formReady ? "Continue" : "Done: back to my choices";
    $$("input[name=route]").forEach(function (r) { r.checked = r.value === wanted; });
    $("#area-mark").hidden = wanted !== "mark";
    areaTool.outlines = plantsBy("replace").map(function (pl) { return pl.points; });
    areaTool.keptOutlines = plantsBy("keep").map(function (pl) { return pl.points; });
    var src = check.photoUrl || $(".preview").src;
    photo.onload = function () {
      photo.onload = null;
      areaTool.setup(photo.naturalWidth, photo.naturalHeight);
      areaTool.badge();
      updateStatus();
      if (maskUrl) {
        areaTool.loadMaskUrl(maskUrl).then(function (ok) {
          if (ok || only) { updateStatus(); } else { suggestArea(); }
        });
      } else if (!only) {
        suggestArea();
      }
      if (wanted === "mark" && !only) { showTips(false); }
    };
    photo.src = src;
    if (photo.complete && photo.naturalWidth && photo.onload) { photo.onload(); }
    step.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function wireArea() {
    areaTool.wire();
    $("#area-auto").addEventListener("click", suggestArea);
    $("#plants-next").addEventListener("click", function () {
      if (state.formReady && state.quickTarget === "plants") { backToForm(); return; }
      openArea(state.areaCheck, state.areaPrefs, state.areaMaskUrl);
    });
    $$("input[name=route]").forEach(function (r) { r.addEventListener("change", applyRoute); });
    $("#area-help").addEventListener("click", function () { showTips(true); });
    $("#area-tips-ok").addEventListener("click", function () {
      try {
        if ($("#area-tips-hide").checked) { window.localStorage.setItem("yv_area_tips_hidden", "1"); }
        else { window.localStorage.removeItem("yv_area_tips_hidden"); }
      } catch (e) { /* private browsing: just close */ }
      $("#area-tips").hidden = true;
      $("#area-help").focus();
    });
    $("#area-tips").addEventListener("keydown", function (event) {
      if (event.key === "Escape") { $("#area-tips-ok").click(); }
    });
    $("#area-next").addEventListener("click", function () {
      if (areaRoute() === "mark" && areaTool.coverage() < 0.005) {
        $("#area-status").textContent = needsArea() ? "Please highlight the area you want designed first." : "Please mark at least one area to redesign.";
        return;
      }
      if (state.formReady) { backToForm(); return; }  // marking from "More choices": back to the choices, as they were
      openPreferences(state.areaCheck, state.areaPrefs);
      useMeasuredSize();
      $("#design-form").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    $("#mask-show").addEventListener("change", function () { $("#compare-mask").hidden = !this.checked; });
  }

  // ---------- steps 3-5: preferences ----------
  function setRadio(form, name, value) {
    var input = value && form.querySelector("input[name=" + name + "][value='" + value + "']");
    if (input) { input.checked = true; }
  }

  function setChecks(form, name, values) {
    $$("input[name=" + name + "]", form).forEach(function (c) { c.checked = (values || []).indexOf(c.value) >= 0; });
  }

  // Features that belong to one yard, not to the homeowner: not carried from a front yard to a back yard.
  var YARD_FEATURES = ["patio_seating", "path_walkway", "shade_tree", "vegetable_beds", "fire_pit", "seat_walls", "fountain", "synthetic_turf"];
  var DEFAULTS = { budget: "not_sure", upkeep: "not_sure", colors: "no_pref", change: "balanced" };

  function labelOf(form, name, value) {
    var input = $("input[name=\"" + name + "\"][value=\"" + value + "\"]", form);
    var text = input && (input.parentNode.querySelector("strong") || input.parentNode.querySelector("span:not(.swatch)"));
    return text ? text.textContent.trim() : value;
  }

  /** The choices that came from the last design, and a line that says so (v19.1). */
  function carryOver(form, last, area) {
    var carried = {};
    Object.keys(last || {}).forEach(function (k) { carried[k] = last[k]; });
    var yard = function (a) { return a === "left" || a === "right" || a === "side" ? "side" : a; };
    if (last && last.from_area && area && yard(last.from_area) !== yard(area)) {
      carried.features = (last.features || []).filter(function (f) { return YARD_FEATURES.indexOf(f) < 0; });
    }
    carried.features = (carried.features || []).filter(function (f) { return !whyNot(f, yard(area) || "front", state.yardFacts); });
    var names = [];
    if (carried.style) { names.push(labelOf(form, "style", carried.style)); }
    ["budget", "upkeep", "colors", "change"].forEach(function (k) {
      if (carried[k] && carried[k] !== DEFAULTS[k]) { names.push(labelOf(form, k, carried[k])); }
    });
    ["uses", "features", "avoid"].forEach(function (k) {
      (carried[k] || []).forEach(function (v) { names.push(labelOf(form, k, v)); });
    });
    $("#carried").hidden = !names.length;
    $("#carried-list").textContent = names.join(", ");
    return carried;
  }

  function clearCarried() {
    var form = $("#design-form");
    $$("input[name=style]", form).forEach(function (r) { r.checked = false; });
    Object.keys(DEFAULTS).forEach(function (k) { setRadio(form, k, DEFAULTS[k]); });
    ["uses", "features", "avoid"].forEach(function (k) { setChecks(form, k, []); });
    $$("input[name=features]", form).forEach(function (i) { i.dataset.was = ""; });
    $("#carried").hidden = true;
    state.pathSuggested = false;
    updatePathHint();
    updateBackHint();
    updateLawnHint();
    updateMoreSummary();
    $("#design-form").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /** "Path or walkway": say why it's suggested, and where to paint it when the homeowner marks the area. */
  function updatePathHint() {
    var form = $("#design-form");
    var hint = $("#path-hint");
    if (!hint) { return; }
    var on = !!$("input[name=features][value=path_walkway]:checked", form);
    var lines = [];
    if (on && state.pathSuggested && chosenArea().kind === "front") { lines.push(state.pathSuggested); }
    if (on && areaRoute() === "mark") {
      lines.push("You're choosing the area yourself, so the path can only go where you painted: include the strip " +
                 "from the sidewalk (or driveway) to the porch steps in step 3.");
    }
    hint.hidden = !lines.length;
    hint.textContent = lines.join(" ");
  }

  /** A back yard without somewhere to sit looks like a front yard (v26). Suggested, never added without asking:
      it changes the cost. */
  function updateBackHint() {
    var form = $("#design-form"), hint = $("#back-hint");
    if (!hint) { return; }
    var patio = $("input[name=features][value=patio_seating]", form);
    var fire = $("input[name=features][value=fire_pit]", form);
    hint.hidden = chosenArea().kind !== "back" || patio.parentNode.hidden || (fire.checked && !patio.checked);
    $("#back-hint-text").textContent = patio.checked
      ? "A patio or seating area is part of this design and its cost estimate."
      : "Back yards usually work best with somewhere to sit. It adds to the cost estimate.";
    $("#back-hint-btn").textContent = patio.checked ? "Take it out" : "Add a patio or seating area";
  }

  function openPreferences(check, prefs) {
    var form = $("#design-form");
    var fill = check.prefill || {};
    state.yardFacts = yardFacts(check, prefs);
    // A style picked on the home page wins over last time's (and isn't listed as carried over).
    var fromHome = !prefs && state.startStyle;
    var lastPrefs = Object.assign({}, state.me.last_prefs || {});
    if (fromHome) { delete lastPrefs.style; }
    var last = prefs || carryOver(form, lastPrefs, fill.area);
    var homeStyle = fromHome ? state.startStyle : null;
    if (fromHome) { last = Object.assign({}, last, { style: homeStyle }); state.startStyle = null; }
    if (prefs) { $("#carried").hidden = true; }
    // Choices remembered from last time (style, budget, uses...), then this photo's findings.
    setRadio(form, "style", last.style);
    setRadio(form, "budget", last.budget || "not_sure");
    setChecks(form, "uses", last.uses);
    setChecks(form, "features", last.features);
    setRadio(form, "upkeep", last.upkeep || "not_sure");
    setRadio(form, "colors", last.colors || "no_pref");
    setChecks(form, "avoid", last.avoid);
    setRadio(form, "change", last.change || "balanced");
    form.elements.notes.value = (prefs && prefs.notes) || "";
    // "More choices" stays folded for a new photo (v23); changing a design opens it.
    state.moreTracked = false;
    if (prefs) { openMore(); } else { $("#more-choices").open = false; }

    // Changing an existing design keeps its view; a new photo asks which view it is.
    state.formEdit = prefs && state.editView ? { view: state.editView, area: state.editArea } : null;
    state.editView = null;
    state.editArea = null;
    var guess = guessArea(fill.area);
    // A photo from a spot you've designed before (ADR-0021): that area and view.
    state.viewGuess = !prefs && !check.not_home && !state.nextArea && check.view_guess && homeArea(check.view_guess.area) ? check.view_guess : null;
    if (state.viewGuess) { guess = state.viewGuess.area; }
    var selected = prefs ? (prefs.area === "other" ? slugArea(prefs.area_label) : prefs.area)
      : (state.nextArea || guess || "front");
    state.nextArea = null;
    renderAreaPicker(selected, guess);
    var seen = state.viewGuess ? homeArea(state.viewGuess.area) : null;
    var seenView = seen ? findView(seen, state.viewGuess.view) : null;
    $("#area-guess").hidden = !guess || !!prefs || notHome();
    $("#area-guess").textContent = seenView ? "This looks like a spot you've designed before: your " + seen.label.toLowerCase() +
      (viewsOf(seen).length > 1 ? " (" + viewName(seen, seenView) + ")" : "") + ". Change it if it's a new spot."
      : guess ? "From your photo, this looks like " +
      (fill.area === "side" ? "a side yard" : "your " + (fill.area === "back" ? "back" : "front") + " yard") +
      ". Change it if we got it wrong." : "";
    setRadio(form, "sideUse", (prefs && prefs.side_use) || "path");
    // No proper walk to the front door in the photo: suggest one (the homeowner can untick it).
    state.pathSuggested = false;
    if (!prefs && !check.needs_area && (fill.area || "front") === "front" && (fill.entry_walk === "none" || fill.entry_walk === "narrow")) {
      setChecks(form, "features", (last.features || []).concat(["path_walkway"]));
      state.pathSuggested = fill.entry_walk === "none"
        ? "Path suggested from your photo: there's no walk from the street to your front door. Untick it if you'd rather not."
        : "Path suggested from your photo: the way to your front door looks narrow. Untick it if you'd rather not.";
    }
    updatePathHint();
    setRadio(form, "sun", (prefs && prefs.sun) || fill.sun || "not_sure");
    var sunHint = $(".sun-hint", form);
    sunHint.hidden = !fill.sun;
    sunHint.textContent = fill.sun ? "Pre-filled from your photo. Change it if you know better." : "";

    var hint = $(".estimate-hint", form);
    var sqft = form.elements.sqft;
    state.estimateValue = null;
    if (fill.sqft_low && fill.sqft_high) {
      var mid = Math.round((fill.sqft_low + fill.sqft_high) / 2 / 10) * 10;
      state.estimateValue = mid;
      hint.hidden = false;
      hint.textContent = "From your photo we estimate about " + fill.sqft_low.toLocaleString() + "–" +
        fill.sqft_high.toLocaleString() + " sq ft" + (fill.sqft_basis ? " (judged from the " + fill.sqft_basis.replace(/^the /i, "") + ")" : "") +
        ". Please confirm or adjust it. It drives the cost estimate.";
      sqft.value = (prefs && prefs.sqft) || mid;
    } else {
      hint.hidden = true;
      sqft.value = (prefs && prefs.sqft) || (check.needs_area ? "" : 600);
    }
    if (check.needs_area) {      // the photo can't tell how big the highlighted part is, and the price follows the size
      state.estimateValue = null;
      if (!prefs) { sqft.value = ""; }
      hint.hidden = false;
      hint.textContent = "About how big is the area you highlighted? It drives the cost estimate. For scale: a parking space is about 160 sq ft.";
      openMore();
    }

    var hasLawn = fill.has_lawn !== false && !check.needs_area;
    $("#lawn-set").hidden = !hasLawn;
    setRadio(form, "lawn", (prefs && prefs.lawn !== "no_lawn" && prefs.lawn) || "replace_part");

    var keepBox = $("#keep-options");
    keepBox.innerHTML = "";
    var candidates = check.needs_area ? [] : fill.keep_candidates || [];      // what they highlighted changes
    candidates.forEach(function (name) {
      var label = document.createElement("label");
      label.className = "chip";
      var input = document.createElement("input");
      input.type = "checkbox"; input.name = "keep"; input.value = name;
      input.checked = prefs ? (prefs.keep || []).indexOf(name) >= 0 : true;
      var span = document.createElement("span");
      span.textContent = name;
      label.appendChild(input); label.appendChild(document.createTextNode(" ")); label.appendChild(span);
      keepBox.appendChild(label);
    });
    $("#keep-set").hidden = candidates.length === 0;
    $("#view-name").value = "";
    $("#first-view-name").value = "";
    onAreaChange(true, prefs);
    if (homeStyle) {  // matching another area would switch the style: keep the one picked on the home page
      setRadio(form, "style", homeStyle);
      onStyleChange(homeStyle);
    }
    state.nextView = null;
    state.formReady = true;
    renderSubmitNote();
    state.lawnNote = null;
    updateLawnHint();
    $("#area-set").hidden = true;
    $("#area-change").setAttribute("aria-expanded", "false");
    updateRouteRow();
    updateMoreSummary();
    form.hidden = false;
    setStatus($(".form-status", form), "");
  }

  // ---------- the quick start (v23) ----------
  // A new photo goes straight to three choices: area (from the photo), style and
  // budget. Every plant we found is kept and YardViz decides what changes; both,
  // and everything else, are under "More choices".
  function openQuick(check) {
    state.replace = {};
    setRoute("auto");
    areaTool.reset();
    $("#step-plants").hidden = true;
    $("#step-area").hidden = true;
    openPreferences(check, null);
    $("#design-form").scrollIntoView({ behavior: "smooth", block: "start" });
    fetchOutlines();
  }

  // The plant outlines protect the plants you keep, so they're asked for while you
  // choose a style; the design waits for them if they're still on their way.
  function fetchOutlines() {
    var photo = state.photo;
    loadSuggestion(photo).then(function () {
      if (state.photo === photo && state.formReady) { useMeasuredSize(); fitFeatures(false); updateRouteRow(); updateMoreSummary(); }
    });
  }

  // v25.3: the outlines come with a size measured from the photo (the garage door is the ruler). It
  // replaces the first estimate, unless the homeowner typed their own number.
  function measuredSize() {
    var size = state.suggestion && state.suggestionFor === state.photo && state.suggestion.sqft;
    return size && chosenArea().kind === "front" ? Math.round((size[0] + size[1]) / 2 / 10) * 10 : null;
  }
  function useMeasuredSize() {
    var form = $("#design-form"), field = form.elements.sqft, mid = measuredSize();
    if (!mid || state.estimateValue === null || parseInt(field.value, 10) !== state.estimateValue) { return; }
    state.estimateValue = mid;
    field.value = mid;
    $(".estimate-hint", form).textContent = "Measured from your photo: about " + state.suggestion.sqft[0].toLocaleString() + "–" +
      state.suggestion.sqft[1].toLocaleString() + " sq ft. Please confirm or adjust it. It drives the cost estimate.";
  }

  // v23.1: matching copies the other view's plants and materials, so a different
  // style turns it off (the server skips it too) rather than blending two styles.
  function onStyleChange(style) {
    var src = state.matchSource;
    if (state.matchOn && src && src.pick && src.pick.style_key && src.pick.style_key !== style) {
      setMatch(false);
      $("#match-hint").textContent = "Off, because you picked a different style from your " +
        (src.within ? src.viewPhrase : src.label) + ". Turn it on to use the same style and plants.";
    }
    var form = $("#design-form");
    if (style === "family_lawn_lite" && !$("#lawn-set").hidden) {
      var lawn = $("input[name=lawn]:checked", form);
      if (lawn && lawn.value === "replace_all") {
        setRadio(form, "lawn", "replace_part");
        state.lawnNote = "Family lawn-lite keeps a small lawn, so we set this to \"Replace part of it\".";
      }
    }
  }

  function lawnConflict() {
    var form = $("#design-form"), style = $("input[name=style]:checked", form), lawn = $("input[name=lawn]:checked", form);
    return !$("#lawn-set").hidden && style && style.value === "family_lawn_lite" && lawn && lawn.value === "replace_all";
  }

  function updateLawnHint() {
    var hint = $("#lawn-hint");
    var text = lawnConflict() ? "Family lawn-lite keeps a small lawn. Choose \"Replace part of it\", or another style for no lawn."
      : state.lawnNote || "";
    state.lawnNote = null;
    hint.textContent = text;
    hint.hidden = !text;
  }

  function openMore() {
    var more = $("#more-choices");
    if (!more.open) { state.moreAuto = true; more.open = true; }
  }

  function renderSubmitNote() {
    var me = state.me || {}, left = me.designs_left_today || 0;
    var count = left + (left === 1 ? " design" : " designs") + " left today";
    // v29.1: with the free design used, a dead button said "no email needed" below every choice they had made.
    var trial = !!me.guest && left <= 0 && me.designs_enabled !== false;
    $("#trial-done").hidden = !trial;
    $("#design-form .quick-submit button[type=submit]").hidden = trial;
    $("#submit-note").hidden = trial;
    if (trial) {
      var had = (me.designs || []).length > 0;
      $("#trial-done-head").textContent = had ? "Your free design is ready." : "Today's free trial designs are all taken.";
      $("#trial-done-text").textContent = had ? "Save it with your email to make " + moreWithEmail() + " today."
        : "Sign in with your email to make this one now.";
      $("#trial-done .hint").hidden = !had;
      $("#trial-save").textContent = had ? "Save my design and continue free" : "Continue with my email";
    }
    $("#submit-note").textContent = left <= 0 && !me.guest ? "You've used today's designs. New ones start after midnight Pacific." : hasPass() ? "A minute or two · " + count
      : me.guest ? "Free · a minute or two · no email needed"
      : "Free · a minute or two · " + count;
  }

  // ---------- choices kept while a guest signs in (v29.1) ----------
  var PENDING = "yv_pending_choices", PENDING_HOURS = 24;
  function keepChoices() {
    var form = $("#design-form"), f = form.elements, area = chosenArea();
    var ticked = function (name) { return $$("input[name=" + name + "]:checked", form).map(function (c) { return c.value; }); };
    var kept = { at: Date.now(), photo: (state.me.designs || []).length ? state.photo : null,      // only a designed photo moves to the account
      route: areaRoute(),
      replace: plantsBy("replace").map(function (pl) { return pl.label; }),
      mask: areaRoute() === "mark" && areaTool.ready ? areaTool.exportMask() : null,
      prefs: { area: area.kind, area_label: area.kind === "other" ? area.label : undefined, side_use: f.sideUse && f.sideUse.value,
        sqft: parseInt(f.sqft.value, 10) || undefined, style: f.style.value, budget: f.budget.value, uses: ticked("uses"),
        features: ticked("features"), keep: ticked("keep"), lawn: $("#lawn-set").hidden ? "no_lawn" : f.lawn.value, sun: f.sun.value,
        upkeep: f.upkeep.value, colors: f.colors.value, avoid: ticked("avoid"), change: f.change.value, notes: f.notes.value.trim() } };
    try { window.localStorage.setItem(PENDING, JSON.stringify(kept)); } catch (e) { /* private window: they choose again */ }
  }
  // After the sign-in link: the photo and the choices, once, and only when the photo came along to this account.
  function takeChoices() {
    var kept = null;
    try { kept = JSON.parse(window.localStorage.getItem(PENDING) || "null"); } catch (e) { kept = null; }
    if (!kept || !state.me) { return false; }
    if (state.me.guest && Date.now() - kept.at <= PENDING_HOURS * 3600000) { return false; }      // still waiting for the link
    try { window.localStorage.removeItem(PENDING); } catch (e) { /* ignore */ }
    if (!/^[0-9a-f]{32}$/.test(kept.photo || "") || !kept.prefs || Date.now() - kept.at > PENDING_HOURS * 3600000 ||
        /^#pass/.test(window.location.hash) || state.me.designs_left_today <= 0) { return false; }
    state.editPrefs = kept.prefs;
    state.editRoute = kept.route;
    state.editMaskUrl = kept.mask;
    state.editReplaceLabels = kept.replace;
    state.flash = "You're signed in and your design is saved. Your choices are still here.";
    history.replaceState(null, "", window.location.pathname + "#p=" + kept.photo);
    return true;
  }

  // ---------- "keep" and "replace" for the same plant (v29.1, keep.js) ----------
  function isReplaced(pl) { return !!state.replace[pl.id]; }
  function syncKeep() {
    var plants = (state.suggestionFor === state.photo && state.suggestion && state.suggestion.plants) || [];
    var off = [], unsure = [];
    $$("#keep-options input[name=keep]").forEach(function (box) {
      var now = window.YVKeep.state(box.value, plants, isReplaced);
      if (now === "gone" && box.checked) { box.checked = false; box.setAttribute("data-replaced", "1"); }
      else if (now !== "gone" && box.getAttribute("data-replaced")) { box.checked = true; box.removeAttribute("data-replaced"); }
      if (box.getAttribute("data-replaced")) { off.push(box.value); }
      if (now === "unsure" && box.checked) { unsure.push(box.value); }
    });
    var text = off.length ? "You chose to replace \u201c" + off.join("\u201d and \u201c") + "\u201d, so it's no longer on the list of things to keep." +
        (/\btree|oak\b/i.test(off.join(" ")) ? " A big tree takes years to grow back." : "")
      : unsure.length ? "\u201c" + unsure.join("\u201d and \u201c") + "\u201d is still on the list of things to keep. Untick it if that's what you're replacing." : "";
    ["#keep-note", "#keep-changed"].forEach(function (id) { $(id).textContent = text; $(id).hidden = !text; });
  }
  function wireKeep() {
    $("#keep-options").addEventListener("change", function (event) {
      var box = event.target;
      if (box.name !== "keep" || !box.checked) { return; }
      box.removeAttribute("data-replaced");
      var plants = (state.suggestionFor === state.photo && state.suggestion && state.suggestion.plants) || [];
      if (window.YVKeep.state(box.value, plants, isReplaced) === "gone") {       // ticked again: that plant stays after all
        window.YVKeep.meant(box.value, plants).forEach(function (pl) { delete state.replace[pl.id]; });
      }
      updateRouteRow();
      updateMoreSummary();
    });
    $("#trial-save").addEventListener("click", function () {
      keepChoices();
      state.signinNote = (state.me.designs || []).length ? "Your email saves the design you made and gives you " + moreWithEmail() + " today."
        : "Sign in to make your design now.";
      window.location.hash = "signin";
    });
  }

  function backToForm(message) {
    $("#step-plants").hidden = true;
    $("#step-area").hidden = true;
    $("#design-form").hidden = false;
    openMore();
    updateRouteRow();
    updateMoreSummary();
    setStatus($("#route-status"), message || "");
    $("#route-set").scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function setRoute(value) {
    $$("input[name=route]").forEach(function (r) { r.checked = r.value === value; });
  }

  function plantPhrase(n) { return n + (n === 1 ? " plant" : " plants"); }

  function updateRouteRow() {
    var mark = areaRoute() === "mark" && areaTool.ready;
    var loaded = !!(state.suggestion && state.suggestionFor === state.photo);
    syncKeep();
    var kept = plantsBy("keep").length, replaced = plantsBy("replace").length;
    var plantsLine = !loaded ? "Finding the plants in your photo…"
      : replaced ? "Replacing " + plantPhrase(replaced) + (kept ? ", keeping " + plantPhrase(kept) : "") + "."
      : kept ? "Keeping all " + plantPhrase(kept) + " we found."
      : "";
    $("#route-summary").textContent = (mark
      ? "You marked " + Math.max(1, Math.round(areaTool.coverage() * 100)) + "% of the photo. Anything you didn't mark stays exactly as in your photo."
      : "YardViz decides: we redesign the lawn and beds and keep the house, garage and driveway.") +
      (plantsLine ? " " + plantsLine : "");
    if (needsArea()) { $("#route-summary").textContent = "You highlighted " + Math.max(1, Math.round(areaTool.coverage() * 100)) + "% of the photo. Everything else stays exactly as in your photo."; }
    $("#route-plants").hidden = needsArea() || (loaded && kept + replaced === 0);
    $("#route-plants").textContent = replaced ? "Change which plants" : "Replace some plants";
    $("#route-mark").textContent = mark ? "Edit my marking" : "Mark the area myself";
    $("#route-auto").hidden = !mark || needsArea();
  }

  function updateMoreSummary() {
    var form = $("#design-form"), f = form.elements, bits = [];
    var sqft = parseInt(f.sqft.value, 10);
    if (sqft) { bits.push("About " + sqft.toLocaleString() + " sq ft"); }
    if (!$("#lawn-set").hidden) {
      var lawn = $("input[name=lawn]:checked", form);
      if (lawn) { bits.push(labelOf(form, "lawn", lawn.value).toLowerCase().replace(" it", " the lawn")); }
    }
    var replaced = plantsBy("replace").length;
    var keptPlants = plantsBy("keep").length + $$("input[name=keep]:checked", form).length;
    if (replaced) { bits.push("replacing " + plantPhrase(replaced)); }
    else if (keptPlants) { bits.push("keeping what we found"); }
    bits.push(areaRoute() === "mark" && areaTool.ready ? "you marked the area" : "YardViz decides what changes");
    var extras = $$("input[name=features]:checked", form).map(function (c) { return c.value; });
    var walk = !!state.pathSuggested && extras.indexOf("path_walkway") >= 0;
    if (walk) { bits.push("a walk to your door, suggested from your photo"); }
    var others = extras.length - (walk ? 1 : 0);
    if (others) { bits.push(others + (walk ? " more" : "") + (others === 1 ? " extra" : " extras")); }
    var ideas = $$("#features-ideas input:not(:checked)", form).length;
    if (ideas) { bits.push(ideas + (ideas === 1 ? " idea" : " ideas") + " for your yard"); }
    if (hasPass() && state.chosen.length) { bits.push(state.chosen.length + " of your plants"); }
    var text = bits.join(" · ");
    $("#more-summary").textContent = text.charAt(0).toUpperCase() + text.slice(1);
  }

  function renderAreaSummary() {
    var a = chosenArea(), h = homeArea(a.id);
    var name = a.id === "other-new" ? ($("#area-name").value.trim() || "A new area") : a.label;
    var v = chosenView(), view = h && v && !v.isNew ? findView(h, v.id) : null;
    $("#area-summary-name").textContent = name + (view && viewsOf(h).length > 1 ? " · " + viewName(h, view) : "");
    var fromPhoto = state.viewGuess ? state.viewGuess.area === a.id
      : guessArea((state.check && state.check.prefill || {}).area) === a.id;
    $("#area-summary-note").textContent = state.formEdit ? "" : fromPhoto ? "from your photo" : "";
    var img = $("#area-summary-img"), src = (state.check && state.check.photoUrl) || $(".preview").src;
    if (src && img.getAttribute("src") !== src) { img.src = src; }
    img.hidden = !src;
  }

  function wireQuick() {
    $("#area-change").addEventListener("click", function () {
      var set = $("#area-set"), show = set.hidden;
      set.hidden = !show;
      this.setAttribute("aria-expanded", String(show));
      this.textContent = show ? "Done" : "Change";
      if (show) { var r = $("#design-form input[name=area]:checked"); if (r) { r.focus(); } }
    });
    $("#area-name").addEventListener("input", renderAreaSummary);
    $("#route-plants").addEventListener("click", function () {
      track("plants_step_opened");
      state.quickTarget = "plants";
      setStatus($("#route-status"), "");
      openPlants(state.check, null, null);
    });
    $("#route-mark").addEventListener("click", function () {
      track("mark_step_opened");
      state.quickTarget = "area";
      setStatus($("#route-status"), "");
      if (areaRoute() === "mark" && areaTool.ready) {  // already marked: show it again, as it was
        $("#design-form").hidden = true;
        $("#step-area").hidden = false;
        $("#area-next").textContent = "Done: back to my choices";
        areaTool.resize();
        $("#step-area").scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
      state.editRoute = "mark";
      openArea(state.check, null, null);
    });
    $("#route-auto").addEventListener("click", function () {
      setRoute("auto");
      areaTool.reset();
      state.replace = {};
      updateRouteRow();
      updateMoreSummary();
    });
    $("#more-choices").addEventListener("toggle", function () {
      // Counted once per form, only when someone opens it (not when we open it for them).
      if (this.open && state.formReady && !state.moreTracked && !state.moreAuto) { state.moreTracked = true; track("more_choices_opened"); }
      state.moreAuto = false;
    });
    var form = $("#design-form");
    form.addEventListener("change", function (event) {
      var t = event.target;
      if (t.name === "style") { onStyleChange(t.value); }
      if (t.name === "style" || t.name === "lawn") { updateLawnHint(); }
      updateMoreSummary();
    });
    form.addEventListener("input", function (event) { if (event.target.name === "sqft") { updateMoreSummary(); } });
  }

  function reopenPhoto(photoId) {
    api("/api/photos/" + photoId).then(function (check) {
      showNew(false);
      resetPhoto();
      state.photo = photoId;
      state.check = check;
      state.anyway = !!(check.not_home || check.needs_area);      // they said yes when they made the design they are changing
      state.localWarnings = [];
      $(".photo-row").hidden = false;
      $(".preview").src = check.photoUrl;
      $(".file-name").textContent = "Your earlier photo";
      showCheck(check);
      $(".privacy-box").hidden = true;
      if (check.needs_area) {
        openArea(check, state.editPrefs, state.editMaskUrl);
      } else if (state.editRoute === "mark" || state.editMaskUrl || (state.editReplaceLabels || []).length) {
        openPlants(check, state.editPrefs, state.editMaskUrl);
      } else {
        setRoute("auto");
        openPreferences(check, state.editPrefs);
        fetchOutlines();
        state.editRoute = null;
        state.editReplaceLabels = null;
      }
      state.editPrefs = null;
      state.editMaskUrl = null;
    }).catch(function (err) {
      if (err.signedOut) { return; }
      showNew(true);
      setStatus($("#photo-status"), err.message, "error");
    });
  }

  function wireDesignForm() {
    var form = $("#design-form");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var statusEl = $(".form-status", form);
      var f = form.elements;
      var sqft = parseInt(f.sqft.value, 10);
      if (!state.photo) { return setStatus(statusEl, "Please choose a photo of your yard.", "error"); }
      if (lawnConflict()) {
        openMore();
        updateLawnHint();
        $("#lawn-set").scrollIntoView({ behavior: "smooth", block: "center" });
        return setStatus(statusEl, "Family lawn-lite keeps a small lawn: choose \"Replace part of it\", or another style.", "error");
      }
      if (!(sqft >= 50 && sqft <= 20000)) {
        openMore();
        f.sqft.focus();
        return setStatus(statusEl, "Please enter a size between 50 and 20,000 sq ft (under More choices).", "error");
      }
      var checked = function (name) { return $$("input[name=" + name + "]:checked", form).map(function (c) { return c.value; }); };
      var body = {
        photoId: state.photo, anyway: !!state.anyway,
        area: f.area.value, sqft: sqft, sqftFromEstimate: state.estimateValue === sqft,
        style: f.style.value, budget: f.budget.value,
        uses: checked("uses"), features: checked("features"), keep: checked("keep"),
        lawn: $("#lawn-set").hidden ? "no_lawn" : f.lawn.value,
        sun: f.sun.value, upkeep: f.upkeep.value, colors: f.colors.value,
        avoid: checked("avoid"), change: f.change.value, notes: f.notes.value.trim()
      };
      var chosenA = chosenArea();
      body.area = chosenA.kind;
      if (chosenA.kind === "other") {
        body.areaLabel = chosenA.id === "other-new" ? $("#area-name").value.trim() : chosenA.label;
        if (body.areaLabel.length < 2) {
          $("#area-set").hidden = false;
          $("#area-change").setAttribute("aria-expanded", "true");
          $("#area-name").focus();
          return setStatus(statusEl, "Please name this area, for example \"Pool area\".", "error");
        }
      }
      if (chosenA.kind === "left" || chosenA.kind === "right") { body.sideUse = f.sideUse.value; }
      if (chosenA.kind === "other") { body.connectsTo = f.connectsTo.value || "none"; }
      var cv = chosenView();
      if (cv) {
        if (!cv.id) {
          $("#view-set").scrollIntoView({ behavior: "smooth", block: "center" });
          return setStatus(statusEl, "Please choose which view of this area the photo shows.", "error");
        }
        body.view = cv.isNew ? "new" : cv.id;
        if (cv.isNew) {
          body.viewLabel = $("#view-name").value.trim();
          if (body.viewLabel.length < 2) {
            $("#view-name").focus();
            return setStatus(statusEl, "Please name this view, for example \"Right of the driveway\".", "error");
          }
          if (!$("#first-view-row").hidden && $("#first-view-name").value.trim()) {
            body.firstViewLabel = $("#first-view-name").value.trim();
          }
        }
      }
      if (state.matchOn && state.matchSource) {
        body.match = state.matchSource.id;
        if (state.matchSource.within) { body.matchView = state.matchSource.viewId; }
      }
      body.route = areaRoute();
      body.replace = plantsBy("replace").map(function (pl) { return pl.id; });
      if (hasPass() && state.chosen.length) { body.plants = state.chosen.map(function (pl) { return pl.id; }); }
      if (body.route === "mark" && areaTool.ready) {
        if (areaTool.coverage() < 0.005) {
          openMore();
          $("#route-set").scrollIntoView({ behavior: "smooth", block: "center" });
          return setStatus(statusEl, "Please mark at least one area to redesign, or let YardViz decide (under More choices).", "error");
        }
        body.mask = areaTool.exportMask();
      }
      var button = $("button[type=submit]", form);
      button.disabled = true;
      setStatus(statusEl, "Starting your design…");
      // The plant outlines asked for in the quick start (v23): the server reads them to keep your plants.
      var outlines = state.suggestionPending && state.pendingFor === state.photo ? state.suggestionPending : Promise.resolve();
      outlines.then(function () {
        if (body.sqftFromEstimate && measuredSize()) { body.sqft = measuredSize(); }
        return api("/api/designs", { method: "POST", body: body });
      }).then(function (result) {
        state.me.designs_left_today = Math.max(0, state.me.designs_left_today - 1);
        state.me.last_prefs = Object.assign({}, body, { from_area: body.area });
        rememberDesign({ id: result.id, status: "queued",
          prefs: { labels: { style: $("strong", $("input[name=style]:checked", form).closest("label")).textContent, area: labelOfArea() } } });
        window.location.hash = "d=" + result.id;
      }).catch(function (err) {
        setStatus(statusEl, err.message, "error");
      }).then(function () { button.disabled = false; });
    });
  }

  // ---------- design status and result ----------
  // The design finished while this tab was in the background: say so once the visitor comes back to it.
  function seenWhenShown(id) {
    document.addEventListener("visibilitychange", function back() {
      if (document.visibilityState !== "visible") { return; }
      document.removeEventListener("visibilitychange", back);
      fetch("/api/designs/" + id + "?seen=1", { credentials: "same-origin" }).catch(function () { /* the email may still come */ });
    });
  }

  function loadDesign(id, startedAt) {
    // "seen" tells the server not to send the "your design is ready" email: only while the page is in view.
    var inView = document.visibilityState === "visible";
    api("/api/designs/" + id + (inView ? "?seen=1" : "")).then(function (d) {
      if (d.guest === !!(state.me && state.me.guest)) { rememberDesign(d); }
      if (d.status === "done") {
        state.progressStarted = null;
        if (!inView) { seenWhenShown(id); }
        renderResult(d);
        if (state.toPlants === id) { state.toPlants = null; openSwaps(); }
        return;
      }
      if (d.status === "rejected" || d.status === "failed") {
        $("#problem-text").textContent = d.message || "Something went wrong. Please try another photo.";
        state.problemId = id;
        $("#problem-delete").hidden = false;
        setStatus($("#problem-status"), "");
        return showView("problem");
      }
      showProgress(d.status, !!((d.prefs || {}).not_home || (d.prefs || {}).highlighted));
      if (Date.now() - startedAt > POLL_LIMIT_MS) {
        $("#progress-text").textContent = "This is taking longer than usual. Refresh this page in a few minutes; your design will appear here.";
        return;
      }
      state.pollTimer = setTimeout(function () { loadDesign(id, startedAt); }, POLL_MS);
    }).catch(function (err) {
      if (err.signedOut) { return; }
      $("#problem-text").textContent = err.message;
      $("#problem-delete").hidden = true;
      showView("problem");
    });
  }

  var PROGRESS_NOW = [
    "Checking sun, size and what to keep…",
    "Choosing plants that thrive in Sacramento summers…",
    "Placing plants in drifts and layers, tallest at the back…",
    "Pricing the plan against your budget…",
    "Drawing your new yard…",
    "Checking the drawing against your photo…"
  ];

  function showProgress(status, once) {
    var now = $("#progress-now");
    if (!state.progressStarted) { state.progressStarted = Date.now(); }
    var i = Math.min(PROGRESS_NOW.length - 1, Math.floor((Date.now() - state.progressStarted) / 9000));
    // The first drawing that passes our check ends it. Some designs need two or three.
    now.textContent = Date.now() - state.progressStarted > 80000
      ? once ? "Still working. This can take a few minutes." : "Still working. When a drawing doesn't pass our check, we draw it again, so this can take a few minutes." : PROGRESS_NOW[i];
    var order = ["queued", "processing", "done"];
    var reached = order.indexOf(status);
    $$(".progress-steps li").forEach(function (li, i) {
      li.className = i < reached ? "done" : i === reached ? "active" : "";
    });
    if ($("#view-progress").hidden) { showView("progress"); }
  }

  function fillList(el, items, render) {
    el.innerHTML = "";
    (items || []).forEach(function (item) {
      var li = document.createElement("li");
      render(li, item);
      el.appendChild(li);
    });
  }

  function money(n) { return "$" + Number(n).toLocaleString("en-US"); }

  function renderResult(d) {
    state.design = d;
    var p = d.prefs, lab = p.labels, a = d.analysis || {}, e = d.estimate || {}, q = d.quality || {};
    $("#result-title").textContent = lab.area + ": " + lab.style;
    var meta = ["About " + Number(p.sqft).toLocaleString() + " sq ft", "Budget: " + lab.budget];
    var out = e.features_out || [];  // asked for, but not in the picture or the cost (ADR-0047)
    var shown = lab.features.filter(function (_name, i) { return out.indexOf((p.features || [])[i]) < 0; });
    if (shown.length) { meta.push(shown.join(", ")); }
    $("#result-meta").textContent = meta.join(" · ");

    // Both images are the same size (the worker lines them up), so the
    // slider never rescales anything while you drag. image_size gives the box
    // its shape before the images arrive, so the page doesn't jump.
    var slider = window.YVCompare.init($("#compare"));
    slider.set(50, false);
    slider.show(d.before_url, d.after_url, d.image_size || null);
    var maskImg = $("#compare-mask");
    $("#mask-toggle").hidden = !d.mask_url;
    $("#mask-show").checked = false;
    maskImg.hidden = true;
    if (d.mask_url) { maskImg.src = d.mask_url; }

    $("#not-home-note").hidden = !(p.not_home || p.highlighted);
    $("#rough-why").textContent = p.not_home ? "This photo doesn't look like a home yard" : "This photo shows little ground to plant";
    var note = $("#quality-note");
    var failed = q.checked && !q.passed;
    note.hidden = !(failed || q.look_for);
    note.textContent = !failed ? q.look_for || "" : (q.look_for ? q.look_for + " " : "") + (q.note ? "Our quality check noticed: " + q.note + " " : "This version didn't fully pass our quality check. ") +
      "Try another version for a different take.";

    $("#summary").textContent = a.design_summary || "";
    fillList($("#zones"), a.zones, function (li, z) {
      var strong = document.createElement("strong");
      strong.textContent = z.where.charAt(0).toUpperCase() + z.where.slice(1) + ": ";
      li.appendChild(strong);
      li.appendChild(document.createTextNode(z.design));
    });
    $("#zones-title").hidden = !(a.zones && a.zones.length);
    fillList($("#materials"), a.materials, function (li, t) { li.textContent = t; });
    $("#care").textContent = a.care || "";
    $("#care-title").hidden = !a.care;
    var lockQty = !!passOffer();  // no Pass on sale, or already bought: nothing to lock
    fillList($("#plants"), a.plants, function (li, plant) {
      var strong = document.createElement("strong");
      var look = document.createElement("a");
      look.href = "https://www.google.com/search?q=" + encodeURIComponent("site:calscape.org " + plant.name);
      look.target = "_blank";
      look.rel = "noopener";
      look.title = "Look up " + plant.name + " on Calscape (California Native Plant Society)";
      look.textContent = plant.name;
      strong.appendChild(look);
      li.appendChild(strong);
      if (plant.chosen) {
        var mine = document.createElement("span");
        mine.className = "pp-mine";
        mine.textContent = "Your pick";
        li.appendChild(document.createTextNode(" "));
        li.appendChild(mine);
      }
      if (plant.water) {
        var badge = document.createElement("span");
        badge.className = "water water-" + plant.water.replace(" ", "-");
        badge.textContent = plant.water === "not rated" ? "water not rated" : plant.water + " water";
        if (plant.water_source) { badge.title = "Water use from WUCOLS (UC Davis) for the Central Valley"; }
        li.appendChild(document.createTextNode(" "));
        li.appendChild(badge);
      }
      if (plant.existing) {  // v24.3: kept, not bought
        var kept = document.createElement("span");
        kept.className = "pp-mine plant-kept";
        kept.textContent = "Already in your yard";
        li.appendChild(document.createTextNode(" "));
        li.appendChild(kept);
      }
      if (plant.why) { li.appendChild(document.createTextNode(" — " + plant.why)); }
      if (lockQty && !plant.existing) {
        var lock = document.createElement("span"), free = d.plant_preview;
        lock.className = "plant-lock";
        if (free && free.name === plant.name) {        // one plant's row, free (ADR-0059)
          lock.className = "plant-lock plant-free";
          lock.textContent = free.quantity + " \u00d7 " + free.container;
          li.appendChild(lock);
          return;
        }
        lock.setAttribute("role", "img");
        lock.setAttribute("aria-label", "How many and pot size: with the Project Pass");
        lock.innerHTML = LOCK_SVG + '<span class="rp-bar"></span>';
        li.appendChild(lock);
      }
    });
    $("#plants-qty-head").hidden = !lockQty;
    var qtyNote = $("#plants-qty-note");
    var hasPassNow = !!(state.me && state.me.pass && state.me.pass.active_until);
    qtyNote.hidden = !(lockQty || hasPassNow);
    qtyNote.textContent = hasPassNow ? "How many of each, pot sizes and materials are in your project plan."
      : d.plant_preview ? "One for free: of all the plants for about " + Number(d.plant_preview.bed_sqft).toLocaleString("en-US") + " sq ft of beds, " +
          (d.plant_preview.quantity === 1 ? "one is " + d.plant_preview.name + ", in a " + d.plant_preview.container + " pot, with " + d.plant_preview.spacing_ft + " ft of room."
            : "about " + d.plant_preview.quantity + " are " + d.plant_preview.name + ", in " + d.plant_preview.container + " pots, planted " + d.plant_preview.spacing_ft +
              " ft apart.") + " The Project Pass has this for every plant."
      : "How many of each and pot sizes come with the Project Pass.";
    $("#estimate-range").textContent = money(e.low) + " – " + money(e.high);
    $("#estimate-measured").hidden = !e.measured;
    $("#estimate-measured").textContent = measuredNote(e);
    $("#estimate-basis").textContent = e.basis ? "Based on " + e.basis + "." : "";
    fillList($("#estimate-parts"), d.estimate_parts, function (li, part) {
      var label = document.createElement("span");
      label.textContent = part.label;
      var val = document.createElement("span");
      val.textContent = money(part.low) + " – " + money(part.high);
      li.appendChild(label);
      li.appendChild(val);
    });
    var note = $("#budget-note");
    note.hidden = !d.prefs.budget_fit;
    if (d.prefs.budget_fit) {
      note.textContent = "Budget version" + ((state.fitChanges || []).length ? ": " + state.fitChanges.join("; ") + "." : ".") +
        (e.over_budget ? " Still over, so the plan suggests what to do first." : " The ballpark now fits your budget.");
    }
    var fit = $("#fit-budget"), left = state.me ? state.me.designs_left_today : 0;
    // Only when the low end is over: that is when the server has a lighter version to make (estimate.fit_budget).
    // The lighter version is made for the photo's size, so a yard that is only over by the tape has none to offer (ADR-0076).
    var gap = budgetStatus(e, d.prefs) === "over" && !(e.measured && e.photo_low <= e.budget_max);
    fit.hidden = !gap || !!d.prefs.budget_fit;
    if (gap) {
      $("#fit-budget-btn").textContent = "Redesign this to fit my " + d.prefs.labels.budget + " budget";
      $("#fit-budget-btn").disabled = left <= 0;
      $("#fit-budget-hint").textContent = left > 0
        ? "Makes a new version with lighter choices, such as fewer extras or a smaller change. Uses 1 of today's " + left + " designs."
        : "No designs left today. Come back tomorrow" + (passOffer() ? ", or get the Project Pass for more." : ".");
    }
    renderRebate(d);
    $("#estimate-note").textContent = e.note || "";
    // v24.1: say plainly how the ballpark compares with the budget (the launch plan's release test).
    var budgetLine = $("#budget-line"), status = budgetStatus(e, p);
    var yours = "your budget (" + String(e.budget || "").replace(/^Under /, "under ") + ")";
    budgetLine.textContent = !status ? ""
      : status === "within" ? "Fits " + yours + "."
      : status === "partial" ? "Near " + yours + ". The high end is about " + money(e.budget_gap_max) + " over it."
      : status === "edge" ? "Only the lowest estimate fits " + yours + "."
      : "Over " + yours + (e.budget_gap_min ? " by at least " + money(e.budget_gap_min) : "") + ".";
    budgetLine.className = "budget-line" + (status === "over" || status === "edge" ? " over" : status === "partial" ? " near" : "");
    $("#phasing").hidden = !a.phasing;
    $("#phasing").textContent = a.phasing ? "Doing it in phases: " + a.phasing : "";

    var left = state.me ? state.me.designs_left_today : 0;
    var guest = !!(state.me && state.me.guest);
    // A visitor whose free design is used gets a way forward, not switched-off buttons.
    var trialUsed = guest && left <= 0;
    $("#variant-btn").hidden = trialUsed;
    $("#save-jump").hidden = !trialUsed;
    $("#variant-btn").disabled = left <= 0;
    $("#variant-hint").textContent = left > 0 ? "Each new version uses 1 of today's " + left + " remaining designs."
      : guest ? "Free with your email, and you can make " + moreWithEmail() + " today." : "No designs left today.";
    $("#variant-pass").hidden = guest || left > 0 || !passOffer();
    if (guest && gap && left <= 0) {
      $("#fit-budget-hint").textContent = "Save this design with your email to make a version that fits your budget today.";
    }
    $("#fit-budget-btn").hidden = trialUsed;
    renderSave(d);
    renderChangePlants(d);
    if (d.match && d.match.label) {
      $("#result-meta").textContent += d.match.within
        ? " · Matched to your other view" + (d.match.view_label ? ": " + d.match.view_label : "")
        : " · Matched to your " + d.match.label;
    }
    state.metaBase = $("#result-meta").textContent;
    $("#delete-open").hidden = !!d.quote_requested;  // landscapers have it: kept (the server says so too)
    $("#delete-open").setAttribute("aria-expanded", "false");
    $("#delete-confirm").hidden = true;
    $("#view-rename").hidden = true;
    $("#view-rename-form").hidden = true;
    $("#more-rename").hidden = true;
    setMore(false);
    $("#design-details").open = false;
    $("#pick-btn").hidden = true;
    $("#home-card").hidden = true;
    loadHome().then(function () { if (state.design && state.design.id === d.id) { renderHome(d); } });
    $("#edit-btn").disabled = !d.photo_id;

    state.shareOpen = false;
    renderShare(d);
    renderPassOffer(d);
    renderUse(d);
    var buying = state.buyFor === d.id && !!passOffer();
    state.buyFor = null;
    track("result_viewed");

    // v24: quotes open from "I'd like a landscaper to do it"; the card stays closed until then.
    $("#quote-card").hidden = true;
    var done = !!d.quote_requested;
    $("#pro-btn").hidden = done;
    $("#pro-done").hidden = !done;
    setStatus($("#pro-status"), "");
    $("#quote-done").hidden = !done;
    $("#quote-form").hidden = true;
    $("#quote-open").hidden = done;
    $("#quote-open").setAttribute("aria-expanded", "false");
    $("#quote-intro").hidden = done;
    $("#quote-form").dataset.designId = d.id;
    showView("result");
    if (buying) { startCheckout($("#rp-btn"), $("#rp-status"), $("#ns-diy")); }
  }

  // ---------- one question about the design (ADR-0077) ----------
  function renderUse(d) {
    var said = d.answer || {};
    showUse(said.use);
    $("#ask-form").hidden = true;
    $("#ask-missing").value = said.missing || "";
    setStatus($("#ask-status"), said.use ? "✓ Your answer is saved. You can change it any time." : "");
  }

  function showUse(use) {
    $$("#ask-card [data-use]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.use === use)); });
  }

  function wireUse() {
    // The tap is saved by itself, so an answer counts even when nothing is typed.
    function send(d, use, missing, thanks) {
      setStatus($("#ask-status"), "Saving…");
      return api("/api/designs/" + d.id + "/answer", { method: "POST", body: { use: use, missing: missing } }).then(function () {
        d.answer = { use: use, missing: missing };
        if (state.design === d) { setStatus($("#ask-status"), thanks, "ok"); }
        return true;
      }).catch(function (err) {
        if (state.design === d) { showUse((d.answer || {}).use); setStatus($("#ask-status"), err.message, "error"); }
        return false;
      });
    }
    $$("#ask-card [data-use]").forEach(function (b) {
      b.addEventListener("click", function () {
        var d = state.design;
        showUse(b.dataset.use);
        $("#ask-form").hidden = false;
        $("#ask-send").disabled = $("#ask-missing").value.trim() === ((d.answer || {}).missing || "");
        send(d, b.dataset.use, (d.answer || {}).missing || "", "✓ Your answer is saved.");
      });
    });
    // Nothing is left to do after the tap, so the button waits until something new is typed.
    $("#ask-missing").addEventListener("input", function () {
      $("#ask-send").disabled = this.value.trim() === (((state.design || {}).answer || {}).missing || "");
    });
    $("#ask-form").addEventListener("submit", function (event) {
      event.preventDefault();
      var d = state.design, on = $("#ask-card [aria-pressed=true]");
      if (!on) { return setStatus($("#ask-status"), "Pick Yes, Maybe or No first.", "error"); }
      $("#ask-send").disabled = true;
      send(d, on.dataset.use, $("#ask-missing").value.trim(), "✓ Your comment is saved. Thank you!").then(function (ok) {
        $("#ask-send").disabled = ok;
        if (ok && state.design === d) { $("#ask-form").hidden = true; }
      });
    });
  }

  // ---------- change the plants in a finished design (ADR-0019) ----------
  function renderChangePlants(d) {
    var a = d.analysis || {};
    var guest = !!(state.me && state.me.guest);
    state.swaps = {};
    state.adds = [];
    var changed = $("#pp-changed");
    changed.hidden = !(d.plant_changes && d.plant_changes.length);
    changed.textContent = changed.hidden ? "" : "Changed in this version: " + d.plant_changes.join("; ") + ".";
    var box = $("#pp-change");
    box.hidden = guest || !(a.plants && a.plants.length);
    if (box.hidden) { return; }
    var open = hasPass();
    $("#pp-change-open").hidden = !open;
    $("#pp-change-locked").hidden = open || !passOffer();
    $("#pp-change-panel").hidden = true;
    $("#pp-change-open").setAttribute("aria-expanded", "false");
    if (open) { window.YVPlants.load(true); renderSwaps(); }
  }

  function changeList() {
    var out = [];
    Object.keys(state.swaps).forEach(function (from) { out.push(from + " → " + state.swaps[from].name); });
    state.adds.forEach(function (p) { out.push("Added " + p.name); });
    return out;
  }

  function renderSwaps() {
    var a = (state.design && state.design.analysis) || {};
    var list = $("#pp-swaps");
    list.textContent = "";
    (a.plants || []).forEach(function (plant) {
      var li = document.createElement("li");
      li.className = "pp-swap" + (state.swaps[plant.name] ? " swapped" : "");
      var row = document.createElement("div");
      row.className = "pp-swap-row";
      var name = document.createElement("span");
      name.className = "pp-swap-name";
      name.textContent = plant.name;
      if (state.swaps[plant.name]) {
        var arrow = document.createElement("strong");
        arrow.textContent = " → " + state.swaps[plant.name].name;
        name.appendChild(arrow);
      }
      row.appendChild(name);
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "secondary";
      btn.textContent = state.swaps[plant.name] ? "Undo" : "Swap";
      btn.setAttribute("aria-label", (state.swaps[plant.name] ? "Undo the swap for " : "Swap ") + plant.name);
      var box = document.createElement("div");
      box.className = "pp-swap-box";
      box.hidden = true;
      btn.addEventListener("click", function () {
        if (state.swaps[plant.name]) { delete state.swaps[plant.name]; renderSwaps(); return; }
        if (Object.keys(state.swaps).length >= 4) { $("#pp-summary").textContent = "You can swap up to 4 plants at a time."; return; }
        $$(".pp-swap-box", list).forEach(function (b) { b.hidden = true; b.textContent = ""; });
        box.hidden = false;
        window.YVPlants.picker(box, {
          label: "Swap " + plant.name + " for…",
          check: checkPlant, autofocus: true,
          prefs: function () { return state.design.prefs; },
          skip: function () { var s = {}; s[plant.name] = true; return s; },
          onPick: function (picked) { state.swaps[plant.name] = picked; renderSwaps(); }
        });
      });
      row.appendChild(btn);
      li.appendChild(row);
      li.appendChild(box);
      list.appendChild(li);
    });
    var adds = $("#pp-adds");
    adds.textContent = "";
    state.adds.forEach(function (p, i) {
      var li = document.createElement("li");
      var chip = document.createElement("span");
      chip.className = "pp-chip";
      chip.appendChild(document.createTextNode("Add " + p.name));
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "pp-remove";
      remove.setAttribute("aria-label", "Don't add " + p.name);
      remove.textContent = "×";
      remove.addEventListener("click", function () { state.adds.splice(i, 1); renderSwaps(); });
      chip.appendChild(remove);
      li.appendChild(chip);
      adds.appendChild(li);
    });
    var changes = changeList();
    var left = state.me ? state.me.designs_left_today : 0;
    $("#pp-summary").textContent = changes.length ? changes.length + (changes.length === 1 ? " change: " : " changes: ") + changes.join("; ") : "";
    $("#pp-make").disabled = !changes.length || left <= 0;
    $("#pp-make-hint").textContent = left > 0 ? "Uses 1 of today's " + left + " remaining designs. Your plan and shopping list update too."
      : "No designs left today. Come back tomorrow.";
    $("#pp-add-open").hidden = state.adds.length >= 4;
  }

  function openSwaps() {
    var open = $("#pp-change-open");
    if ($("#pp-change").hidden || open.hidden) { return; }
    if ($("#pp-change-panel").hidden) { open.click(); }
    // Pictures and cards above load later and push it down, so go there again, unless the reader has moved.
    var moved = false, there = function () { if (!moved) { open.scrollIntoView({ block: "start" }); } };
    ["wheel", "touchmove", "keydown", "mousedown"].forEach(function (n) { window.addEventListener(n, function () { moved = true; }, { once: true, passive: true }); });
    there(); [300, 900, 2000].forEach(function (ms) { setTimeout(there, ms); });
  }

  function wireChangePlants() {
    $("#pp-change-open").addEventListener("click", function () {
      var panel = $("#pp-change-panel");
      panel.hidden = !panel.hidden;
      this.setAttribute("aria-expanded", String(!panel.hidden));
    });
    $("#pp-change-pass").addEventListener("click", function () { window.location.hash = "pass"; });
    $("#pp-add-open").addEventListener("click", function () {
      var box = $("#pp-add-box");
      window.YVPlants.picker(box, {
        label: "Add a plant", check: checkPlant, autofocus: true,
        prefs: function () { return state.design.prefs; },
        skip: function () { var s = {}; state.adds.forEach(function (p) { s[p.id] = true; }); return s; },
        onPick: function (picked) { state.adds.push(picked); box.textContent = ""; renderSwaps(); $("#pp-add-open").focus(); }
      });
    });
    $("#pp-make").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      var body = {
        swap: Object.keys(state.swaps).map(function (from) { return { from: from, to: state.swaps[from].id }; }),
        add: state.adds.map(function (p) { return p.id; })
      };
      $("#pp-make-hint").textContent = "Starting your new version…";
      api("/api/designs/" + state.design.id + "/plants", { method: "POST", body: body }).then(function (r) {
        state.me.designs_left_today = Math.max(0, state.me.designs_left_today - 1);
        window.location.hash = "d=" + r.id;
      }).catch(function (err) {
        $("#pp-make-hint").textContent = err.message;
        button.disabled = false;
      });
    });
    $("#pp-unlock").addEventListener("click", function () { window.location.hash = "pass"; });
    $("#design-form").addEventListener("change", function (e) {
      if (e.target && /^(sun|avoid|uses)$/.test(e.target.name)) { renderChosen(); }
      if (e.target && e.target.name === "features") { updatePathHint(); updateBackHint(); }
      if (e.target && e.target.name === "sqft") { fitFeatures(false); updatePathHint(); updateBackHint(); updateMoreSummary(); }
      if (e.target && e.target.name === "budget") { layFeatures(); updateMoreSummary(); }
    });
    $("#carried-clear").addEventListener("click", clearCarried);
    $("#features-show").addEventListener("click", function () {
      state.yardFacts.all = true;
      fitFeatures(false);
      var first = $$("input[name=features]", $("#design-form")).filter(function (i) { return !i.parentNode.hidden; })[0];
      if (first) { first.focus(); }  // the button is gone now
    });
    $("#back-hint-btn").addEventListener("click", function () {
      var patio = $("input[name=features][value=patio_seating]", $("#design-form"));
      patio.checked = !patio.checked;
      patio.dispatchEvent(new Event("change", { bubbles: true }));
      updateMoreSummary();
    });
    $$("input[name=route]").forEach(function (r) { r.addEventListener("change", updatePathHint); });
  }

  function wireResultActions() {
    $("#variant-btn").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      api("/api/designs/" + state.design.id + "/variant", { method: "POST" }).then(function (r) {
        state.me.designs_left_today = Math.max(0, state.me.designs_left_today - 1);
        window.location.hash = "d=" + r.id;
      }).catch(function (err) {
        $("#variant-hint").textContent = err.message;
        button.disabled = false;
      });
    });
    $("#variant-pass").addEventListener("click", function () { window.location.hash = "pass"; });
    $("#fit-budget-btn").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      $("#fit-budget-hint").textContent = "Starting a version that fits your budget…";
      api("/api/designs/" + state.design.id + "/variant", { method: "POST", body: { fitBudget: true } }).then(function (r) {
        state.fitChanges = r.changes || [];
        state.fitFits = r.fits;
        window.location.hash = "d=" + r.id;
      }).catch(function (err) {
        $("#fit-budget-hint").textContent = err.message;
        button.disabled = false;
      });
    });
    $("#edit-btn").addEventListener("click", function () {
      state.editPrefs = state.design.prefs;
      state.editMaskUrl = state.design.mask_url || null;
      state.editRoute = state.design.route || null;
      state.editReplaceLabels = state.design.replace_labels || null;
      state.editView = state.design.view_id || null;
      state.editArea = state.design.area_id || null;
      window.location.hash = "p=" + state.design.photo_id;
    });
  }

  // ---------- saving a guest design (ADR-0017) ----------
  function moreWithEmail() {
    var more = Math.max(0, (state.me.signed_in_daily_limit || 3) - (state.me.daily_limit || 1));
    return more + " more design" + (more === 1 ? "" : "s");
  }

  function renderSave(d) {
    var guest = !!(state.me && state.me.guest);
    $("#save-card").hidden = !guest;
    $("#pro-first").hidden = !guest;
    if (!guest) { return; }
    $("#save-more").textContent = moreWithEmail();
    $("#save-until").textContent = d.expires_at
      ? " (this one on " + new Date(d.expires_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric" }) + ")" : "";
  }

  function wireSave() {
    wireEmailLink($("#save-form"), $("#save-status"), null,
      "Check your inbox: the link in our email saves this design to your account and signs you in. " +
      "It can take a minute, and may land in spam.");
    wireEmailLink($("#rp-form"), $("#rp-form-status"), "pass",
      "Check your inbox: the link in our email saves this design and takes you to checkout. " +
      "It can take a minute, and may land in spam.");
  }

  // A guest's email form: sends the sign-in link that saves their design.
  function wireEmailLink(form, status, next, sent) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var email = form.elements.email.value.trim();
      if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(email)) { return setStatus(status, "Please enter a valid email address.", "error"); }
      var button = $("button[type=submit]", form);
      button.disabled = true;
      setStatus(status, "Sending…");
      var body = { email: email, agree: true, updates: !!(form.elements.updates && form.elements.updates.checked) };
      if (next) { body.next = next; }
      api("/api/auth/start", { method: "POST", body: body })
        .then(function () { setStatus(status, sent, "ok"); })
        .catch(function (err) { setStatus(status, err.message, "error"); })
        .then(function () { button.disabled = false; });
    });
  }

  // ---------- share link (ADR-0013) ----------
  function renderShare(d) {
    var card = $("#share-card"), share = d.share, toggle = $("#share-toggle");
    toggle.hidden = !d.shareable || !!(state.me && state.me.guest);
    toggle.textContent = share ? "Shared · manage link" : "Share";
    if (!state.shareOpen || !d.shareable) { card.hidden = true; toggle.setAttribute("aria-expanded", "false"); }
    $("#share-status").textContent = "";
    $("#share-status").className = "form-status";
    $("#share-off").hidden = !!share;
    $("#share-on").hidden = !share;
    $("#share-confirm").checked = false;
    if (!share) { return; }
    var url = share.url;
    var text = d.prefs.labels.area + " makeover: " + d.prefs.labels.style + " style, Greater Sacramento. Made with YardViz.";
    $("#share-url").value = url;
    $("#share-until").textContent = new Date(share.expires_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
    $("#share-fb").href = "https://www.facebook.com/sharer/sharer.php?u=" + encodeURIComponent(url);
    $("#share-pin").href = "https://www.pinterest.com/pin/create/button/?url=" + encodeURIComponent(url) +
      "&media=" + encodeURIComponent(url + "/pin.jpg") + "&description=" + encodeURIComponent(text);
    $("#share-open").href = url;
    $("#share-native").hidden = !navigator.share;
  }

  function shareStatus(text, ok) {
    var el = $("#share-status");
    el.textContent = text;
    el.className = "form-status " + (ok ? "ok" : "error");
  }

  function wireShare() {
    $("#share-create").addEventListener("click", function () {
      var button = this;
      if (!$("#share-confirm").checked) { shareStatus("Please tick the box to confirm your photo is OK to share.", false); return; }
      button.disabled = true;
      api("/api/designs/" + state.design.id + "/share", { method: "POST", body: { confirm: true } }).then(function (r) {
        state.design.share = r.share;
        renderShare(state.design);
        shareStatus("Your link is ready.", true);
      }).catch(function (err) { shareStatus(err.message, false); }).then(function () { button.disabled = false; });
    });
    $("#share-copy").addEventListener("click", function () {
      var input = $("#share-url");
      var done = function () { shareStatus("Link copied.", true); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(input.value).then(done, function () { input.select(); shareStatus("Press Ctrl+C (or Cmd+C) to copy.", true); });
      } else { input.select(); shareStatus("Press Ctrl+C (or Cmd+C) to copy.", true); }
    });
    $("#share-url").addEventListener("focus", function () { this.select(); });
    $("#share-native").addEventListener("click", function () {
      navigator.share({ title: "My yard makeover", text: "See my yard's before and after, made with YardViz.", url: $("#share-url").value })
        .catch(function () {});
    });
    $("#share-stop").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      api("/api/designs/" + state.design.id + "/unshare", { method: "POST" }).then(function () {
        state.design.share = null;
        renderShare(state.design);
        shareStatus("Sharing is off. The link stops working within 10 minutes.", true);
      }).catch(function (err) { shareStatus(err.message, false); }).then(function () { button.disabled = false; });
    });
  }

  function budgetStatus(e, p) {
    if (!e || !e.budget || !p || p.budget === "not_sure") { return ""; }
    return e.budget_status || (e.over_budget ? "over" : "within");
  }

  // ---------- Project Pass on the result ----------
  var offerSeen = null;
  // v24: the "I'll do it myself" side of the two choices under the design.
  function renderPassOffer(d) {
    var pass = (state.me && state.me.pass) || {};
    var offer = passOffer(), card = $("#next-step");
    $("#rp-open").href = "/plan.html#d=" + d.id;
    $("#rp-open").hidden = !pass.active_until;
    $("#rp-map").href = "/plan.html#d=" + d.id + "&map";
    $("#rp-map").hidden = !pass.active_until || !((d.prefs || {}).area === "front" || ((d.prefs || {}).area === "other" && d.prefs.photo_area === "front"));
    // Until the City's deadline, a design that replaces lawn leads with the rebate application (ADR-0033).
    var rebateFirst = !!offer && d.grass_sqft > 0 && Date.now() < REBATE_DEADLINE;
    $("#rp-rebate").hidden = !rebateFirst;
    $("#rp-general-title").hidden = rebateFirst;
    $("#rp-general").hidden = rebateFirst;
    $("#rp-btn").hidden = !offer;
    $("#rp-form").hidden = true;
    setStatus($("#rp-form-status"), "");
    $("#rp-fine").hidden = !offer;
    $("#rp-sample").hidden = !!pass.active_until;
    setStatus($("#rp-status"), !offer && !pass.active_until ? "The Project Pass isn't available right now." : "");
    if (pass.active_until) { $("#rp-kicker").textContent = "Project Pass · active until " + pass.active_until_label; }
    if (!offer) { return; }
    $(".rp-price").textContent = offer.price;
    $("#rp-btn").textContent = "Get my plan — " + offer.price;
    $(".rp-per-day").textContent = offer.designs_per_day;
    $(".rp-total").textContent = offer.designs_total || 60;
    $(".rp-days").textContent = offer.days;
    if ("IntersectionObserver" in window) {
      if (offerSeen) { offerSeen.disconnect(); }
      offerSeen = new IntersectionObserver(function (entries) {
        if (entries.some(function (e) { return e.isIntersecting; })) { track("pass_offer_seen"); offerSeen.disconnect(); }
      }, { threshold: 0.4 });
      offerSeen.observe(card);
    } else { track("pass_offer_seen"); }
  }

  // ---------- the rebate offer (v22) ----------
  var LOCK_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" ' +
    'stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>';
  var REBATE_DEADLINE = Date.UTC(2027, 2, 1, 8);  // the City's Feb 28, 2027 deadline, end of day in Pacific time
  var rebateSeen = null;

  // The cost follows the tape once the yard is measured, and the photo's own number stays for reference (ADR-0076).
  function measuredNote(e) {
    return !e.measured ? "" : "Updated using your measurements" + (e.photo_low ? ". From the photo alone it was " + money(e.photo_low) + " – " + money(e.photo_high) : "") + ".";
  }

  function renderRebate(d) {
    var box = $("#rebate-offer");
    // v24.1: no stale offer once the City's deadline has passed (recheck the program, then update this date).
    box.hidden = !(d.grass_sqft > 0) || Date.now() >= REBATE_DEADLINE;
    setStatus($("#rebate-status"), "");
    if (box.hidden) { return; }
    var amount = money(Math.min(5000, Math.floor(d.grass_sqft * 2.5)));
    // v24.3: one of three statuses, from the same checks as the rebate pack. The City's rebate is only
    // for City of Sacramento water customers, so every status says so.
    var rs = d.rebate_status || { status: "unchecked", changes: [] };
    var n = (rs.changes || []).length;
    box.className = "rebate-offer is-" + rs.status;
    $("#rebate-offer-head").textContent = rs.status === "met"
      ? "Does the City of Sacramento send your water bill? This design meets the City's main plant rules."
      : rs.status === "changes"
        ? "Your design needs " + n + (n === 1 ? " change" : " changes") + " to meet the City's rebate rules: " +
          rs.changes.join("; ").toLowerCase() + "."
        : "Does the City of Sacramento send your water bill?";
    var offer = passOffer(), pass = (state.me && state.me.pass) || {};
    $("#rebate-offer-text").textContent =
      "This design replaces about " + Number(d.grass_sqft).toLocaleString() + " sq ft of grass. For City of Sacramento " +
      "water customers, the City's rebate could pay back up to " + amount + " of eligible costs, if " +
      (rs.status === "changes" ? "the design is fixed and your application is approved. " : "your application is approved. ") +
      "Apply by February 28, 2027, and wait for approval before removing any grass. Funds are limited." +
      (pass.active_until ? " Your rebate pack has the draft plant coverage worksheet and the City's steps." : "");
    var btn = $("#rebate-btn"), link = $("#rebate-open");
    btn.hidden = !offer;
    link.hidden = !pass.active_until;
    if (offer) { btn.textContent = "Get my rebate worksheet — " + offer.price; btn.disabled = false; }
    if (pass.active_until) { link.href = "/plan.html#d=" + d.id + "&pack"; link.textContent = "Open my rebate pack"; }
    if (offer && "IntersectionObserver" in window) {
      if (rebateSeen) { rebateSeen.disconnect(); }
      rebateSeen = new IntersectionObserver(function (entries) {
        if (entries.some(function (e) { return e.isIntersecting; })) { track("rebate_offer_seen"); rebateSeen.disconnect(); }
      }, { threshold: 0.5 });
      rebateSeen.observe(box);
    }
  }

  // Unlock with the Pass from anywhere on the result page. The Pass belongs to an
  // account, so a guest gives an email first, right here in the Pass card; the link
  // we send saves the design, signs them in and opens checkout.
  function unlockPass(button, status) {
    if (state.me && state.me.guest) {
      $("#rp-form").hidden = false;
      $("#rp-btn").hidden = true;
      $("#rp-form").scrollIntoView({ block: "center", behavior: "smooth" });
      $("#rp-email").focus({ preventScroll: true });
      return;
    }
    startCheckout(button, status, null);
  }

  // ---------- More: the less-used actions (v22) ----------
  function setMore(open) {
    $("#more-list").hidden = !open;
    $("#more-btn").setAttribute("aria-expanded", String(open));
  }

  function wireMore() {
    $("#more-btn").addEventListener("click", function () { setMore($("#more-list").hidden); });
    $("#more-list").addEventListener("click", function (event) {
      if (event.target.closest("button")) { setMore(false); }
    });
    document.addEventListener("click", function (event) {
      if (!$("#more-list").hidden && !event.target.closest(".more-wrap")) { setMore(false); }
    });
    $(".more-wrap").addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !$("#more-list").hidden) { setMore(false); $("#more-btn").focus(); }
    });
    $("#more-rename").addEventListener("click", function () { $("#view-rename-open").click(); });
    $("#rebate-btn").addEventListener("click", function () {
      track("rebate_offer_clicked");
      unlockPass($("#rebate-btn"), $("#rebate-status"));
    });
  }

  // ---------- Project Pass ----------
  // The button asks the API for a Stripe Payment Link tied to a new order, then
  // goes to Stripe. After paying, Stripe sends the homeowner to /pass.html.
  function startCheckout(button, status, card) {
    button.disabled = true;
    if (card) { card.scrollIntoView({ block: "center" }); }
    setStatus(status, "Opening secure checkout…");
    api("/api/pass/checkout", { method: "POST" }).then(function (r) {
      window.location.href = r.url;
    }).catch(function (err) {
      setStatus(status, err.message, "error");
      button.disabled = false;
    });
  }

  function wirePass() {
    $("#pass-btn").addEventListener("click", function () { startCheckout($("#pass-btn"), $("#pass-status"), $("#pass-card")); });
    $("#rp-btn").addEventListener("click", function () {
      track("pass_offer_clicked");
      unlockPass($("#rp-btn"), $("#rp-status"));
    });
    $("#save-jump").addEventListener("click", function () {
      $("#save-card").scrollIntoView({ block: "center", behavior: "smooth" });
      $("#save-email").focus({ preventScroll: true });
    });
    $("#share-toggle").addEventListener("click", function () {
      state.shareOpen = $("#share-card").hidden;
      $("#share-card").hidden = !state.shareOpen;
      this.setAttribute("aria-expanded", String(state.shareOpen));
      if (state.shareOpen) { $("#share-card").scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    });
    $("#pro-btn").addEventListener("click", function () {
      track("pro_choice_clicked");
      if (state.me && state.me.guest) {
        setStatus($("#pro-status"), "Save this design with your email first.", "");
        setStatus($("#save-status"), "Save your design first. Then you can " + (state.partnersJoined ? "ask licensed landscapers for quotes." : "join the landscaper waitlist."), "");
        $("#save-card").scrollIntoView({ block: "center", behavior: "smooth" });
        $("#save-email").focus({ preventScroll: true });
        return;
      }
      $("#quote-card").hidden = false;
      if ($("#quote-form").hidden) { $("#quote-open").click(); }
      $("#quote-card").scrollIntoView({ block: "start", behavior: "smooth" });
      var first = $("#quote-form input[name=name]");
      if (first) { first.focus({ preventScroll: true }); }
    });
    $("#quote-open").addEventListener("click", function () {
      var form = $("#quote-form"), open = form.hidden;
      form.hidden = !open;
      this.setAttribute("aria-expanded", String(open));
      this.textContent = open ? "Hide" : state.partnersJoined ? "Get quotes" : "Join the waitlist";
      if (open) { form.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    });
    // Coming back from Stripe with the browser's Back button can restore this page
    // from memory, with the button still disabled; reset it.
    window.addEventListener("pageshow", function (event) {
      if (event.persisted) {
        $("#pass-btn").disabled = false;
        setStatus($("#pass-status"), "");
        $("#rp-btn").disabled = false;
        setStatus($("#rp-status"), "");
        $("#rebate-btn").disabled = false;
        setStatus($("#rebate-status"), "");
      }
    });
  }

  // ---------- quotes ----------
  function loadPartners() {
    api("/api/partners").then(function (result) {
      var box = $("#partner-list");
      var partners = result.partners || [];
      box.innerHTML = "";
      var match = $("#quote-form").elements.matchMe;
      if (!partners.length) {
        match.checked = true;
        $("#match-label").hidden = true;
        return;  // the page already says we're still signing them up (v28.5)
      }
      $("#quote-intro").textContent = "Free and no obligation: send this design to up to three licensed landscapers who serve your area.";
      $("#pro-who").textContent = "Up to three licensed local landscapers";
      // The page's own words are for the waitlist; these are for when a landscaper has joined (v28.9).
      state.partnersJoined = true;
      $("#pro-btn").textContent = "Get free quotes";
      $("#pro-done").textContent = "Quote request sent. Check your email for a confirmation.";
      $("#quote-title").textContent = "Ready to hire? Get free quotes";
      if ($("#quote-form").hidden) { $("#quote-open").textContent = "Get quotes"; }
      $("#quote-done-text").textContent = "Your quote request was sent. Check your email for a confirmation.";
      $("#quote-submit").textContent = "Request quotes";
      var title = document.createElement("p");
      title.innerHTML = "<strong>Pick up to three landscapers</strong>";
      box.appendChild(title);
      partners.forEach(function (partner) {
        var label = document.createElement("label");
        label.className = "partner";
        var input = document.createElement("input");
        input.type = "checkbox"; input.name = "partner"; input.value = partner.id;
        var text = document.createElement("span");
        text.textContent = partner.name + (partner.cities ? " · " + partner.cities : "");
        label.appendChild(input); label.appendChild(text);
        if (partner.license) {  // v24.3: check the license yourself, on the CSLB site
          var lic = document.createElement("a");
          lic.href = "https://www.cslb.ca.gov/OnlineServices/CheckLicenseII/LicenseDetail.aspx?LicNum=" + encodeURIComponent(partner.license);
          lic.target = "_blank"; lic.rel = "noopener";
          lic.textContent = "CSLB #" + partner.license;
          label.appendChild(document.createTextNode(" · "));
          label.appendChild(lic);
        }
        box.appendChild(label);
      });
    }).catch(function () { /* partners are optional */ });
  }

  function wireQuoteForm() {
    var form = $("#quote-form");
    form.addEventListener("change", function (event) {
      if (event.target.name === "partner" && $$("input[name=partner]:checked", form).length > 3) {
        event.target.checked = false;
        setStatus($(".form-status", form), "You can pick up to three.", "error");
      }
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var statusEl = $(".form-status", form);
      var f = form.elements;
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
      api("/api/designs/" + form.dataset.designId + "/quote", { method: "POST", body: body }).then(function () {
        form.hidden = true;
        $("#quote-done").hidden = false;
        $("#quote-open").hidden = true;
        $("#quote-intro").hidden = true;
        $("#pro-btn").hidden = true;
        $("#pro-done").hidden = false;
      }).catch(function (err) {
        setStatus(statusEl, err.message, "error");
      }).then(function () { button.disabled = false; });
    });
  }

  $("#step-photo input[type=file]").addEventListener("change", function () {
    if (this.files[0]) { $("#photo-tips").open = false; onPhotoChosen(this.files[0]); }
  });
  wireCover();
  wireAsk();
  wireDesignForm();
  wireKeep();
  wireResultActions();
  wireShare();
  wireQuoteForm();
  wireUse();
  wirePass();
  wireSave();
  wireArea();
  wireQuick();
  wireChangePlants();
  wireHome();
  wireMore();
  loadPartners();
  start();
})();
