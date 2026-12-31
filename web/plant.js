// "Plant my yard" (ADR-0074): the planting map one plant at a time, for a phone in the yard. Every spot is the dig plan's own (plantmap.js), so the two
// can't disagree. What is placed is remembered in this browser only.
(function () {
  "use strict";
  var M = window.YardVizMap, NS = "http://www.w3.org/2000/svg";
  function $(s) { return document.querySelector(s); }
  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function button(text, cls, act) { var b = el("button", text, cls); b.type = "button"; b.addEventListener("click", act); return b; }
  // Feet as a tape shows them, to the inch: 6.5 is "6 ft 6 in".
  function tape(v) {
    var inches = Math.max(0, Math.round(v * 12)), f = Math.floor(inches / 12), i = inches % 12;
    return !f ? i + " in" : f + " ft" + (i ? " " + i + " in" : "");
  }
  // The order to place them: trees, then the widest kinds first, each kind from left to right.
  function order(placed) {
    return placed.slice().sort(function (a, b) { return (b.tree ? 1 : 0) - (a.tree ? 1 : 0) || b.w - a.w || a.key - b.key || a.x - b.x || a.y - b.y; });
  }
  // The closest plant that has its place already, to check a spot against. Small plants may stand under a tree, so that isn't a useful check.
  function neighbor(list, i, far) {
    var q = list[i], best = null;
    list.slice(0, i).forEach(function (o, n) { var d = Math.sqrt((o.x - q.x) * (o.x - q.x) + (o.y - q.y) * (o.y - q.y)); if (d <= (far || 12) && (!best || d < best.d)) { best = { d: d, n: n, q: o }; } });
    return best;
  }
  function id(q) { return q.key + ":" + Math.round(q.x * 100) + ":" + Math.round(q.y * 100); }
  window.YardVizGuide = { tape: tape, order: order, neighbor: neighbor, id: id };
  if (!window.document || !$("#gd-guide")) { return; }

  var sample = window.location.hash === "#sample", hash = /^#d=([0-9a-f]{32})$/.exec(window.location.hash), design = hash && hash[1];
  function message(title, text, label, href) {
    $("#gd-loading").hidden = $("#gd-guide").hidden = true; $("#gd-message").hidden = false;
    $("#gd-title").textContent = title; $("#gd-text").textContent = text; $("#gd-go").textContent = label; $("#gd-go").href = href;
  }
  if (!sample && !design) { return message("Plant my yard", "Open a front yard design first, then choose “Open my project plan” and “Plant my yard”.", "Go to my designs", "/design.html"); }
  $("#gd-back").href = "/plan.html#" + (sample ? "sample" : "d=" + design);
  $("#gd-back").textContent = sample ? "← Sample plan" : "← My plan";

  if (sample) {
    fetch("/examples/sample-plan.json").then(function (r) { return r.json(); }).then(function (p) { start(p, p.yard); }).catch(function () { message("The sample didn't load", "Please try again.", "Back to the sample plan", "/plan.html#sample"); });
  } else {
    M.load(design, function (status, body) {
      if (status === 401) { return message("Sign in on this phone", "Your map is saved with your design. Sign in with the same email, open the design, then choose “Open my project plan” and “Plant my yard”.", "Sign in", "/design.html#signin"); }
      message(status === 402 ? "This comes with the Project Pass" : "We couldn't open your map", body.error || "Please try again in a minute.", "Back to my design", "/design.html#d=" + design);
    }).then(function (p) {
      var why = M.missing(p), m = M.saved(design);
      if (why) { return message("No map for this design", why, "Back to my plan", "/plan.html#d=" + design); }
      if (!m) { return message("Measure your yard first", "A few tape measurements give every plant its spot. It takes about ten minutes.", "Type my measurements", "/plan.html#d=" + design + "&map"); }
      start(p, m);
    }).catch(function (e) { if (e.message !== "plan") { message("We couldn't open your map", "Please try again in a minute.", "Back to my plan", "/plan.html#d=" + design); } });
  }

  function start(p, m) {
    var plants = p.shopping.plants, all = M.layout(m, p), y = all.y, list = order(all.out.placed), box = $("#gd-guide"), slot = "yv_placed_" + (design || "sample"), done = read(), at = 0;
    if (!list.length) { return message("No spots on this map", "None of this design's plants has a spot of its own. Your plan says where they go.", "Back to my plan", $("#gd-back").href); }
    if (!sample) { try { fetch("/api/event", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: "guide_opened" }), keepalive: true }).catch(function () {}); } catch (e) { /* ignore */ } }
    // Spots that moved, because the yard was measured again, start over.
    function read() { var out = {}; try { (JSON.parse(localStorage.getItem(slot)) || []).forEach(function (k) { out[k] = true; }); } catch (e) { /* a new start */ } return out; }
    function save() { try { localStorage.setItem(slot, JSON.stringify(Object.keys(done))); } catch (e) { /* it still works, without a memory */ } }
    function count() { return list.filter(function (q) { return done[id(q)]; }).length; }
    function next(from) { for (var i = 0; i < list.length; i += 1) { var k = (from + i) % list.length; if (!done[id(list[k])]) { return k; } } return -1; }
    function place(i) { at = i; draw(); window.scrollTo(0, 0); }
    function where(q) { return q.y > y.D ? [tape(q.y - y.D - M.SIDEWALK), "past the sidewalk, toward the street"] : [tape(q.y), "from the house wall"]; }

    function draw() {
      var n = count(), q = list[at], pl = plants[q.key], placed = !!done[id(q)], near = neighbor(list, at), deep = where(q), same = list.filter(function (o) { return o.key === q.key; });
      $("#gd-count").textContent = n + " of " + list.length + " placed"; box.textContent = "";
      var bar = el("div", null, "gd-bar"), fill = el("span"); fill.style.width = 100 * n / list.length + "%"; bar.appendChild(fill); box.appendChild(bar);
      var head = el("div", null, "gd-head"), txt = el("div");
      head.appendChild(window.YardVizPhotos.plant(pl.look, function () { return window.YardVizArt.plant(pl.look || {}); }));
      txt.appendChild(el("p", "Plant " + (at + 1) + " of " + list.length, "gd-kicker")); txt.appendChild(el("h1", pl.name));
      txt.appendChild(el("p", (pl.container ? pl.container + " pot" : "") + (same.length > 1 ? " · " + (same.indexOf(q) + 1) + " of " + same.length + " like this" : "")));
      head.appendChild(txt); box.appendChild(head);
      var steps = el("div", null, "gd-steps");
      [["1", tape(q.x), "from the left edge of the yard"], ["2"].concat(deep)].forEach(function (s) { var d = el("div"); d.appendChild(el("span", s[0], "gd-n")); d.appendChild(el("strong", s[1])); d.appendChild(el("span", s[2])); steps.appendChild(d); });
      box.appendChild(steps);
      if (near) { box.appendChild(el("p", "Check: about " + tape(near.d) + " from " + (near.q.key === q.key ? "the nearest " + pl.name + " you placed" : plants[near.q.key].name) + " (plant " + (near.n + 1) + "), center to center.", "gd-check")); }
      box.appendChild(map(q));
      box.appendChild(el("p", at === 0 ? "Stand on the sidewalk facing the house: left is your left. Set the pot down where the two distances meet. Don't dig yet." : "Left is your left when you face the house from the sidewalk.", "gd-side"));

      var acts = el("div", null, "gd-acts");
      acts.appendChild(button("Back", "sh-btn", function () { place((at + list.length - 1) % list.length); }));
      acts.appendChild(button(placed ? "Placed ✓ Undo" : "Placed ✓", placed ? "sh-btn gd-main-btn" : "primary gd-main-btn", function () {
        if (placed) { delete done[id(q)]; save(); return draw(); }
        done[id(q)] = true; save(); var k = next(at + 1); if (k < 0) { finish(); } else { place(k); }
      }));
      acts.appendChild(button(placed ? "Next" : "Skip", "sh-btn", function () { place((at + 1) % list.length); }));
      box.appendChild(acts); box.appendChild(lists());
    }
    function lists() {
      var d = el("details", null, "pg-more gd-all"), ul = el("ol"); d.appendChild(el("summary", "All " + list.length + " plants"));
      list.forEach(function (q, i) { var li = el("li"), b = button((done[id(q)] ? "✓ " : "") + plants[q.key].name, "link", function () { place(i); }); b.setAttribute("aria-label", "Plant " + (i + 1) + ", " + plants[q.key].name + (done[id(q)] ? ", placed" : "")); li.appendChild(b); li.appendChild(el("span", tape(q.x) + " · " + where(q)[0] + (q.y > y.D ? " past the sidewalk" : ""))); ul.appendChild(li); });
      d.appendChild(ul); var again = button("Start over", "sh-btn", function () { done = {}; save(); place(0); }); d.appendChild(again); return d;
    }
    function finish() {
      $("#gd-count").textContent = list.length + " of " + list.length + " placed"; box.textContent = ""; box.appendChild(el("h1", "Every pot is in its place"));
      box.appendChild(map(null)); var ul = el("ul", null, "gd-end"), rest = plants.filter(function (pl) { return !M.mapped(pl); });
      ["Look from the street and from your window. Move any pot you don't like.", "Not sure about a gap? Plants are spaced for their full-grown size."].concat(rest.map(function (pl) { return pl.name + ": " + (pl.container === "seed" ? "scatter the seed in the gaps after planting." : "plant it " + (pl.where || "where your plan says") + "."); }),
        ["Call 811 at least two working days before you dig. It's free.", "Getting the City lawn rebate? Don't remove grass or plant until the City has approved."]).forEach(function (t) { ul.appendChild(el("li", t)); });
      box.appendChild(ul); var go = el("a", "See the build steps", "button"); go.href = $("#gd-back").href; box.appendChild(go); box.appendChild(lists()); window.scrollTo(0, 0);
    }
    // The yard from above with this plant's spot and the two lines to measure.
    function map(now) {
      var S = 400 / y.W, H = 34, deep = y.D + (y.strip ? M.SIDEWALK + y.strip : 0), h = H + deep * S + (y.strip ? 6 : 30), svg = document.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", "-6 0 412 " + h.toFixed(1)); svg.setAttribute("role", "img"); svg.setAttribute("class", "gd-map");
      svg.setAttribute("aria-label", now ? "Your yard from above, with the house at the top and this plant's spot marked" : "Your yard from above with every plant placed");
      function add(tag, a, text) { var n = document.createElementNS(NS, tag); Object.keys(a).forEach(function (k) { n.setAttribute(k, typeof a[k] === "number" ? Math.round(a[k] * 10) / 10 : a[k]); }); if (text) { n.textContent = text; } svg.appendChild(n); }
      function rect(x, v, w, d, fill, line) { add("rect", { x: x * S, y: H + v * S, width: w * S, height: d * S, fill: fill, stroke: line || "none" }); }
      function word(x, v, text, size, color) { add("text", { x: x, y: v, "text-anchor": "middle", "font-size": size || 14, "font-weight": 700, fill: color || "#3D4C43" }, text); }
      add("rect", { x: 0, y: 4, width: 400, height: H - 4, fill: "#B9AD9A" }); word(200, 24, "HOUSE", 15, "#15231B");
      y.beds.forEach(function (b) { rect(b.x, b.y, b.w, b.h, "#F1E7D8", "#C9B596"); }); if (y.lawn) { rect(y.lawn.x, 0, y.lawn.w, y.D, "#D5E8CC"); }
      y.paving.forEach(function (v) { rect(v.x, 0, v.w, y.D, "#DEDEDA"); if (v.w * S > 66) { word((v.x + v.w / 2) * S, H + y.D * S - 8, v.name, 12); } });
      add("rect", { x: 0, y: H + y.D * S, width: 400, height: y.strip ? M.SIDEWALK * S : 26, fill: "#DEDEDA" }); word(200, H + y.D * S + (y.strip ? M.SIDEWALK * S / 2 + 5 : 18), "SIDEWALK", 13);
      y.spots.forEach(function (s) { add("circle", { cx: s.x * S, cy: H + s.y * S, r: s.w * S / 2, fill: "#fff", stroke: "#4D7A52", "stroke-dasharray": "4 3" }); });
      list.forEach(function (q) { if (q === now) { return; } add("circle", { cx: q.x * S, cy: H + q.y * S, r: q.tree ? 9 : Math.max(3, q.w * S / 2 - 1), fill: done[id(q)] ? "#4D9A63" : "#fff", stroke: done[id(q)] ? "#1B6B43" : "#A9B3AB", "fill-opacity": 0.8 }); });
      if (now) {
        var cx = now.x * S, cy = H + now.y * S, base = now.y > y.D ? H + (y.D + M.SIDEWALK) * S : H;
        ["#fff", "#C2410C"].forEach(function (c, i) { add("path", { d: "M0 " + cy + "H" + cx + "M" + cx + " " + base + "V" + cy, stroke: c, "stroke-width": i ? 3 : 7, fill: "none" }); });
        add("circle", { cx: cx, cy: cy, r: 11, fill: "#C2410C", stroke: "#fff", "stroke-width": 3 });
      }
      return svg;
    }
    // Hands are full outside, so the screen stays on where the phone allows it. The phone drops this when you look at something else.
    function awake() { if (navigator.wakeLock && document.visibilityState === "visible") { navigator.wakeLock.request("screen").catch(function () { /* low battery, or not allowed */ }); } }
    awake(); document.addEventListener("visibilitychange", awake);
    $("#gd-loading").hidden = true; box.hidden = false; at = next(0);
    if (at < 0) { at = 0; finish(); } else { draw(); }
  }
})();
