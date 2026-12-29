/* YardViz plant picker (ADR-0019).
 *
 * The checked plant list (plants.json, about 270 plants) loads once and is
 * searched in the browser as you type: no server call, no cost. Only "Not on
 * our list? Check …" asks the server, which looks the plant up once and saves
 * the answer for everyone.
 *
 * window.YVPlants.picker(root, options) builds one type-ahead box (a WAI-ARIA
 * combobox with a listbox): arrow keys move, Enter picks, Escape closes.
 */
(function () {
  "use strict";

  var catalog = null, loading = null, extra = [];
  var WATER = { VL: "Very low water", LO: "Low water", M: "Moderate water", H: "High water" };
  var SUN = { sun: "full sun", "sun-part": "sun or part shade", part: "part shade", shade: "shade" };
  var FILTERS = [
    { key: "wise", label: "Water-wise", test: function (p) { return p.water === "VL" || p.water === "LO"; } },
    { key: "pets", label: "Pet safe", test: function (p) { return p.pet === "S"; } },
    { key: "sun", label: "Full sun", test: function (p) { return p.sun === "sun" || p.sun === "sun-part"; } },
    { key: "shade", label: "Shade", test: function (p) { return p.sun === "part" || p.sun === "shade" || p.sun === "sun-part"; } }
  ];
  var seq = 0;

  function load(withExtra) {
    if (!loading) {
      loading = fetch("/plants.json", { credentials: "same-origin" }).then(function (r) {
        if (!r.ok) { throw new Error("Couldn't load the plant list."); }
        return r.json();
      }).then(function (data) { catalog = data.plants || []; return catalog; });
    }
    if (withExtra) {
      return loading.then(function () {
        return fetch("/api/plants/extra", { credentials: "same-origin" }).then(function (r) {
          return r.ok ? r.json() : { plants: [] };
        }).then(function (d) { extra = d.plants || []; return all(); }, function () { return all(); });
      });
    }
    return loading.then(all);
  }

  function all() { return (catalog || []).concat(extra.filter(function (x) { return !byId(x.id, catalog); })); }
  function byId(id, list) { return (list || all()).filter(function (p) { return p.id === id; })[0] || null; }

  function norm(text) {
    return String(text || "").toLowerCase().replace(/×/g, "x").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, " ").trim();
  }

  // Damerau-Levenshtein distance, small strings only.
  function distance(a, b) {
    var d = [], i, j;
    for (i = 0; i <= a.length; i++) { d[i] = [i]; }
    for (j = 0; j <= b.length; j++) { d[0][j] = j; }
    for (i = 1; i <= a.length; i++) {
      for (j = 1; j <= b.length; j++) {
        var cost = a[i - 1] === b[j - 1] ? 0 : 1;
        d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost);
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) { d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1); }
      }
    }
    return d[a.length][b.length];
  }

  function tokenScore(token, texts) {
    var best = 0;
    texts.forEach(function (t, n) {
      var bonus = n === 0 ? 5 : 0;  // the common name counts a little more
      var words = t.split(" ");
      if (t === token || words.indexOf(token) >= 0) { best = Math.max(best, 100 + bonus); return; }  // a whole word
      if (t.indexOf(token) === 0) { best = Math.max(best, 90 + bonus); return; }
      for (var w = 0; w < words.length; w++) {
        var word = words[w];
        if (word.indexOf(token) === 0) { best = Math.max(best, 80 + bonus); return; }
        if (token.length >= 4) {
          var part = word.slice(0, token.length);
          var dist = distance(token, part);
          if (dist <= (token.length >= 7 ? 2 : 1)) { best = Math.max(best, 40 - dist * 5 + bonus); }
        }
      }
      if (token.length >= 3 && t.indexOf(token) > 0) { best = Math.max(best, 50 + bonus); }
    });
    return best;
  }

  /** Plants matching the query (all words must match), best first. */
  function search(query, filters, skip) {
    var tokens = norm(query).split(" ").filter(Boolean);
    var active = FILTERS.filter(function (f) { return filters && filters[f.key]; });
    var out = [];
    all().forEach(function (p) {
      if (skip && skip[p.id]) { return; }
      if (!active.every(function (f) { return f.test(p); })) { return; }
      var texts = [norm(p.name), norm(p.botanical)].concat((p.aka || []).map(norm));
      var score = 0;
      for (var i = 0; i < tokens.length; i++) {
        var s = tokenScore(tokens[i], texts);
        if (!s) { return; }
        score += s;
      }
      if (!tokens.length) { score = p.group === "W" ? 2 : 1; }
      out.push({ plant: p, score: score + (p.group === "W" ? 1 : 0) });
    });
    out.sort(function (a, b) { return b.score - a.score || a.plant.name.localeCompare(b.plant.name); });
    return out.map(function (x) { return x.plant; });
  }

  function exact(query) {
    var q = norm(query);
    return all().filter(function (p) {
      return norm(p.name) === q || norm(p.botanical) === q;
    })[0] || null;
  }

  /** Plain cautions for this plant in this yard (the server's plants.warnings, in the browser). */
  function warnings(p, prefs) {
    prefs = prefs || {};
    var out = [];
    if (p.water === "NA") { out.push("WUCOLS lists it as not suited to the Central Valley."); }
    else if (p.water === "M" || p.water === "H") { out.push(WATER[p.water] + ": it won't count toward the lawn rebate."); }
    else if (p.source === "ai") { out.push("Its water use isn't checked yet, so it won't count toward the lawn rebate."); }
    else if (p.water !== "VL" && p.water !== "LO") { out.push("Its water use isn't rated, so it won't count toward the lawn rebate."); }
    if (prefs.sun === "full_sun" && (p.sun === "part" || p.sun === "shade")) { out.push("Prefers " + SUN[p.sun] + "; you said the yard gets full sun."); }
    if (prefs.sun === "shade" && p.sun === "sun") { out.push("Needs full sun; you said the yard is mostly shade."); }
    if (p.invasive === "watch") { out.push("On the California Invasive Plant Council's watch list."); }
    else if (p.invasive === "unconfirmed") { out.push("The AI thinks it may be invasive in California; we haven't confirmed that."); }
    else if (p.invasive) { out.push("Rated " + p.invasive + " invasive in California by the California Invasive Plant Council."); }
    var petSafe = (prefs.avoid || []).indexOf("pet_toxic") >= 0 || (prefs.uses || []).indexOf("pets") >= 0;
    if (p.pet === "T" && petSafe) {
      out.push(p.source === "ai" ? "The AI thinks it may be toxic to cats or dogs." : "On the ASPCA list of plants toxic to cats or dogs.");
    }
    if (p.source === "ai") { out.push("We looked this one up with AI; YardViz hasn't checked these facts yet."); }
    return out;
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) { n.className = cls; }
    if (text !== undefined && text !== null) { n.textContent = text; }
    return n;
  }

  function tagList(p) {
    var box = el("span", "pp-tags");
    (p.tags || []).forEach(function (t) {
      var cls = "pp-tag";
      if (/^Rebate OK|^Pet safe|^Very low|^Low water/.test(t)) { cls += " good"; }
      if (/^Moderate|^High|Invasive|Toxic|May be|not rated|Not suited|not checked/i.test(t)) { cls += " warn"; }
      box.appendChild(el("span", cls, t));
    });
    return box;
  }

  /**
   * options: {
   *   label: text for the box, placeholder,
   *   onPick(plant): called with the chosen plant,
   *   skip(): {id: true} of plants to leave out,
   *   prefs(): {sun, avoid, uses} for warnings,
   *   check(name): Promise of {plant, listed, message} (server lookup), or null to hide "Check …",
   *   filters: true to show filter chips,
   *   autofocus: true to focus the box when built
   * }
   */
  function picker(root, options) {
    options = options || {};
    var id = "pp" + (++seq);
    var state = { items: [], active: -1, filters: {}, typed: null };
    root.textContent = "";
    var label = el("label", "pp-label", options.label || "Find a plant or type your own");
    label.htmlFor = id + "-input";
    root.appendChild(label);
    if (options.filters) {
      var chips = el("div", "pp-filters");
      chips.setAttribute("role", "group");
      chips.setAttribute("aria-label", "Show only");
      FILTERS.forEach(function (f) {
        var b = el("button", "pp-filter", f.label);
        b.type = "button";
        b.setAttribute("aria-pressed", "false");
        b.addEventListener("click", function () {
          var on = state.filters[f.key] = !state.filters[f.key];
          b.setAttribute("aria-pressed", String(on));
          refresh(on);  // turning one off closes the list, unless something is typed
        });
        chips.appendChild(b);
      });
      root.appendChild(chips);
    }
    var combo = el("div", "pp-combo");
    var input = el("input", "pp-input");
    input.type = "text";
    input.id = id + "-input";
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", id + "-list");
    input.autocomplete = "off";
    input.spellcheck = false;
    input.maxLength = 60;
    input.placeholder = options.placeholder || "For example: sage, redbud or Salvia";
    var list = el("ul", "pp-list");
    list.id = id + "-list";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", "Plants");
    list.tabIndex = -1;  // Chrome stops at a scrolling list when you press Tab
    list.hidden = true;
    combo.appendChild(input);
    combo.appendChild(list);
    root.appendChild(combo);
    var typed = el("div", "pp-typed");
    typed.hidden = true;
    root.appendChild(typed);
    var status = el("p", "pp-status");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    root.appendChild(status);

    // The list closes without a pick (ADR-0046): press anywhere else, Escape, or the box again. A "Show only" button
    // opens the list without focusing the box, so waiting for the box to lose focus never closed it.
    function pressedOutside(e) {
      if (combo.contains(e.target) || (e.target.closest && e.target.closest(".pp-filter") && root.contains(e.target))) { return; }
      open(false);
    }
    function pressedEscape(e) { if (e.key === "Escape") { open(false); } }

    function open(show) {
      list.hidden = !show;
      var change = show ? "addEventListener" : "removeEventListener";
      document[change]("pointerdown", pressedOutside, true);
      document[change]("keydown", pressedEscape);
      input.setAttribute("aria-expanded", String(!!show));
      if (!show) { input.removeAttribute("aria-activedescendant"); state.active = -1; }
    }

    function refresh(forceOpen) {
      if (!catalog) { return; }
      var q = input.value.trim();
      var skip = options.skip ? options.skip() : {};
      var found = search(q, state.filters, skip).slice(0, 8);
      state.items = found.map(function (p) { return { plant: p }; });
      var canCheck = options.check && norm(q).length >= 3 && !exact(q);
      if (canCheck) { state.items.push({ check: q }); }
      list.textContent = "";
      state.items.forEach(function (item, n) {
        var li = el("li", item.check ? "pp-option pp-check" : "pp-option");
        li.id = id + "-opt-" + n;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", "false");
        if (item.check) {
          li.appendChild(el("span", "pp-name", "Not on our list? Check “" + item.check + "”"));
          li.appendChild(el("span", "pp-facts", "We'll look it up and check water use, sun, size and pet safety."));
        } else {
          var top = el("span", "pp-top");
          top.appendChild(el("span", "pp-name", item.plant.name));
          if (item.plant.source === "approved") { top.appendChild(el("span", "pp-new", "added by homeowners")); }
          li.appendChild(top);
          li.appendChild(el("span", "pp-facts", item.plant.facts));
          li.appendChild(tagList(item.plant));
        }
        li.addEventListener("mousedown", function (e) { e.preventDefault(); });  // keep focus in the box
        li.addEventListener("click", function () { choose(n); });
        list.appendChild(li);
      });
      var show = (q.length > 0 || forceOpen) && state.items.length > 0;
      open(show);
      status.textContent = q && !found.length && !canCheck ? "No plants match “" + q + "”." :
        show ? found.length + (found.length === 1 ? " plant" : " plants") + " found. Use the arrow keys to choose." : "";
    }

    function highlight(n) {
      var opts = list.querySelectorAll("[role=option]");
      if (!opts.length) { return; }
      state.active = (n + opts.length) % opts.length;
      opts.forEach(function (o, i) { o.setAttribute("aria-selected", String(i === state.active)); });
      input.setAttribute("aria-activedescendant", opts[state.active].id);
      opts[state.active].scrollIntoView({ block: "nearest" });
    }

    function choose(n) {
      var item = state.items[n];
      if (!item) { return; }
      if (item.check) { return runCheck(item.check); }
      pick(item.plant);
    }

    function pick(plant) {
      input.value = "";
      typed.hidden = true;
      open(false);
      status.textContent = plant.name + " added.";
      if (options.onPick) { options.onPick(plant); }
    }

    function runCheck(text) {
      open(false);
      status.textContent = "Looking up “" + text + "”…";
      typed.hidden = true;
      options.check(text).then(function (r) {
        if (!r.plant) { status.textContent = r.message || "We couldn't tell which plant that is."; return; }
        status.textContent = "";
        showTyped(r.plant, r.listed);
      }).catch(function (err) { status.textContent = err.message; });
    }

    function showTyped(p, listed) {
      typed.textContent = "";
      var warn = warnings(p, options.prefs ? options.prefs() : {});
      typed.className = "pp-typed" + (warn.length ? " has-warnings" : "");
      var head = el("div", "pp-typed-head");
      var name = el("span", "pp-typed-name");
      name.appendChild(el("strong", null, p.name));
      name.appendChild(el("span", "pp-facts", p.facts + (listed ? " · on our list" : " · we looked it up")));
      head.appendChild(name);
      var add = el("button", "secondary pp-add", warn.length ? "Add anyway" : "Add");
      add.type = "button";
      add.addEventListener("click", function () { if (!listed) { extra.push(p); } pick(p); });
      head.appendChild(add);
      typed.appendChild(head);
      typed.appendChild(tagList(p));
      if (p.note) { typed.appendChild(el("p", "pp-note", p.note)); }
      if (warn.length) {
        var ul = el("ul", "pp-warnings");
        warn.forEach(function (w) { ul.appendChild(el("li", null, w)); });
        typed.appendChild(ul);
      }
      typed.hidden = false;
    }

    input.addEventListener("input", function () { typed.hidden = true; refresh(false); });
    input.addEventListener("focus", function () {
      load(false).then(function () { if (input.value.trim() || options.filters) { refresh(!!input.value.trim()); } });
    });
    var wasOpen = null;  // null: not pressed. A press on the label also clicks the box, and must not open the list again.
    input.addEventListener("pointerdown", function () { wasOpen = !list.hidden; });
    input.addEventListener("click", function () {
      if (wasOpen === true) { open(false); }
      else if (wasOpen === false) { load(false).then(function () { refresh(true); }); }
      wasOpen = null;
    });
    root.addEventListener("focusout", function (e) {  // Tab to something else on the page
      if (e.relatedTarget && !root.contains(e.relatedTarget)) { open(false); }
    });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); if (list.hidden) { refresh(true); } highlight(state.active + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); if (!list.hidden) { highlight(state.active - 1); } }
      else if (e.key === "Enter") {
        if (!list.hidden && state.active >= 0) { e.preventDefault(); choose(state.active); }
        else if (input.value.trim()) {
          e.preventDefault();  // never submit the design form from here
          var hit = exact(input.value);
          if (hit) { pick(hit); } else if (state.items.length === 1 && state.items[0].check) { choose(0); }
          else { refresh(true); }
        }
      } else if (e.key === "Escape" && !list.hidden) { e.preventDefault(); }  // pressedEscape closes it
    });
    load(false).then(function () { if (options.autofocus) { input.focus(); } });
    return { input: input, clear: function () { input.value = ""; typed.hidden = true; open(false); status.textContent = ""; } };
  }

  window.YVPlants = { load: load, search: search, warnings: warnings, picker: picker, byId: byId, tagList: tagList, find: exact,
                      waterLabel: function (code) { return WATER[code] || "Water use not rated"; } };
})();
