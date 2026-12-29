// The planting map on the printable plan (ADR-0062). Every distance comes from the homeowner's tape measure, none from the photo.
// Plain geometry in feet: x runs from the left edge of the yard as seen from the street, y from the house to the sidewalk.
(function () {
  "use strict";
  var GRID = 0.5, HOUSE_GAP = 0.5;
  var COLORS = ["#8FAE8B", "#A999CF", "#DCC878", "#E59A7F", "#85A5D6", "#F0B75C", "#9CC7BE", "#D79ABB", "#B9A78F", "#BFD08A"];

  // The color closest to the flowers, when another plant doesn't have it yet.
  var FLOWER = { green: 0, purple: 1, yellow: 2, tan: 2, red: 3, blue: 4, orange: 5, pink: 7, white: 9 };
  function colors(plants) {
    var used = {}, out = plants.map(function (pl) { var c = pl.look && FLOWER[pl.look.flower]; if (c === undefined || used[c]) { return -1; } used[c] = true; return c; });
    return out.map(function (c, i) {
      for (var k = 0; c < 0 && k < COLORS.length; k += 1) { if (!used[k]) { c = k; used[k] = true; } }
      return COLORS[c < 0 ? i % COLORS.length : c];
    });
  }

  function dist(a, b) { return Math.sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y)); }
  function clamp(n, lo, hi) { return Math.min(hi, Math.max(lo, n)); }

  // The measurements as rectangles. m: {width, depth, drive: {side, width}, walk: {on, left, width}, lawn: {width}, spots: [{x, y, w}]}
  function yard(m) {
    var W = m.width, D = m.depth, paving = [], beds = [], lawn = null;
    var left = 0, right = W, dw = m.drive && m.drive.side !== "none" ? m.drive.width : 0;
    if (dw) {
      if (m.drive.side === "left") { paving.push({ x: 0, w: dw, name: "Driveway" }); left = dw; } else { paving.push({ x: W - dw, w: dw, name: "Driveway" }); right = W - dw; }
    }
    // Lawn that stays lies at the side away from the driveway.
    var lw = m.lawn && m.lawn.width > 0 ? Math.min(m.lawn.width, right - left) : 0;
    if (lw) {
      if (dw && m.drive.side === "right") { lawn = { x: left, w: lw }; left += lw; } else { lawn = { x: right - lw, w: lw }; right -= lw; }
    }
    if (m.walk && m.walk.on) { paving.push({ x: m.walk.left, w: m.walk.width, name: "Walk" }); }
    var cuts = [];
    if (m.walk && m.walk.on) { cuts.push([m.walk.left, m.walk.left + m.walk.width]); }
    var at = left;
    cuts.forEach(function (c) { if (c[0] > at) { beds.push({ x: at, w: Math.min(c[0], right) - at }); } at = Math.max(at, c[1]); });
    if (right > at) { beds.push({ x: at, w: right - at }); }
    beds = beds.filter(function (b) { return b.w >= 1; });
    var spots = m.spots || [];
    var taken = spots.reduce(function (t, s) { return t + Math.PI * s.w * s.w / 4; }, 0), all = beds.reduce(function (t, b) { return t + b.w * D; }, 0);
    return { W: W, D: D, paving: paving, beds: beds, lawn: lawn, spots: spots, sqft: Math.round(Math.max(all * 0.3, all - taken)) };
  }

  // What is wrong with the measurements, in words for the homeowner. "" when they fit together.
  function problem(m) {
    function ok(n, lo, hi) { return typeof n === "number" && isFinite(n) && n >= lo && n <= hi; }
    if (!ok(m.width, 10, 200)) { return "Yard width should be between 10 and 200 ft."; }
    if (!ok(m.depth, 5, 100)) { return "The distance from the house to the sidewalk should be between 5 and 100 ft."; }
    if (m.drive.side !== "none" && !ok(m.drive.width, 6, m.width - 3)) { return "The driveway should be at least 6 ft wide and leave some yard next to it."; }
    if (m.walk.on && (!ok(m.walk.width, 1, 20) || !ok(m.walk.left, 0, m.width - m.walk.width))) { return "The walk doesn't fit in the yard. Check its width and its distance from the left edge."; }
    if (!ok(m.lawn.width, 0, m.width)) { return "The lawn that stays can't be wider than the yard."; }
    if ((m.spots || []).some(function (s) { return !ok(s.x, 0, m.width) || !ok(s.y, 0, m.depth) || !ok(s.w, 0.5, 60); })) { return "Something that stays is outside the yard. Check its distances."; }
    return yard(m).beds.length ? "" : "There's no room left for beds. Check the widths.";
  }

  // Where the plan says a plant goes, as a share of the depth and a side.
  function wish(pl, tall) {
    var t = String(pl.where || "").toLowerCase(), y = tall;
    if (/sidewalk|street|curb|front edge|front of|, front|border/.test(t)) { y = 0.85; }
    if (/house|window|foundation|wall|porch|entry|door|, back|behind|back of/.test(t)) { y = 0.18; }
    return { y: y, by: /driveway/.test(t) ? "Driveway" : /walk|path/.test(t) && !/sidewalk/.test(t) ? "Walk" : "" };
  }

  // Puts every plant in a bed. Largest first, in groups, never on top of each other: `apart` is the share of full width kept between centers.
  // If some don't fit, packs them tighter instead of in their favorite places, and keeps the better of the two.
  function place(y, plants) {
    var nice = arrange(y, plants, false), left = function (o) { return Object.keys(o.short).reduce(function (n, k) { return n + o.short[k]; }, 0); };
    if (!left(nice)) { return nice; }
    var tight = arrange(y, plants, true);
    return left(tight) < left(nice) ? tight : nice;
  }
  function arrange(y, plants, tight) {
    var placed = [], short = {}, rows = plants.map(function (pl, i) { return { pl: pl, key: i, w: Number(pl.mature_width_ft) || 2, n: Number(pl.quantity) || 0, h: (pl.look && pl.look.height) || 2, tree: !!(pl.look && pl.look.kind === "tree") }; })
      .filter(function (r) { return mapped(r.pl); });
    var most = Math.max.apply(null, rows.filter(function (r) { return !r.tree; }).map(function (r) { return r.h; }).concat([1]));
    var points = [];
    y.beds.forEach(function (b, k) {
      for (var i = 0; b.x + i * GRID <= b.x + b.w; i += 1) { for (var j = 0; j * GRID <= y.D; j += 1) { points.push({ x: b.x + i * GRID, y: j * GRID, bed: k }); } }
    });
    function free(p, r, edge, apart) {
      var b = y.beds[p.bed], keep = r.tree ? Math.min(3, b.w / 2 - 0.25) : r.w * edge;
      if (p.x - b.x < keep - 1e-6 || b.x + b.w - p.x < keep - 1e-6 || y.D - p.y < Math.min(keep, y.D / 2) - 1e-6) { return false; }
      if (p.y < (r.tree ? Math.min(r.w / 2, y.D / 2) : Math.max(r.w / 2, HOUSE_GAP)) - 1e-6) { return false; }
      if (y.spots.some(function (s) { return dist(p, s) < s.w / 2 + (r.tree ? 2 : r.w * edge) - 1e-6; })) { return false; }
      return placed.every(function (q) {
        if (q.tree !== r.tree) { return dist(p, q) >= 1.5 + (q.tree ? r.w : q.w) / 2 - 1e-6; }        // small plants grow under a tree, clear of the trunk
        return dist(p, q) >= (q.w + r.w) / 2 * apart - 1e-6;
      });
    }
    rows.sort(function (a, b) { return (b.tree - a.tree) || (b.w - a.w) || (a.key - b.key); });
    // First at full spacing inside the beds. What's left may lean over an edge or touch a neighbor early, down to 85% of the spacing.
    [[0.5, 1], [0.4, 0.92], [0.3, 0.85]].forEach(function (pass) {
      rows.forEach(function (r) {
        var goal = wish(r.pl, r.tree ? 0.4 : 0.8 - 0.6 * r.h / most), near = y.paving.filter(function (p) { return p.name === goal.by; })[0];
        var open = points, group = [], size = r.w >= 5 ? 3 : r.w >= 3 ? 5 : 7;
        while (placed.filter(function (q) { return q.key === r.key; }).length < r.n) {
          open = open.filter(function (p) { return free(p, r, pass[0], pass[1]); });
          if (!open.length) { break; }
          if (group.length >= size) { group = []; }
          var others = placed.filter(function (q) { return q.key === r.key && group.indexOf(q) < 0; }), best = null, low = Infinity;
          open.forEach(function (p) {
            var s = 1.2 * Math.abs(p.y / y.D - goal.y) * y.D;
            if (near) { s += 0.6 * Math.max(0, near.x - p.x, p.x - near.x - near.w); }
            if (tight) { s = p.y + 0.35 * (p.x - y.beds[p.bed].x) + 40 * p.bed; }
            else if (group.length) { s = 3 * Math.min.apply(null, group.map(function (q) { return dist(p, q); })) + 0.3 * s; }
            else if (others.length) { s -= 0.8 * Math.min(12, Math.min.apply(null, others.map(function (q) { return dist(p, q); }))); }
            if (s < low - 1e-9) { low = s; best = p; }
          });
          best = { x: best.x, y: best.y, w: r.w, key: r.key, tree: r.tree, bed: best.bed };
          placed.push(best); group.push(best);
        }
      });
    });
    rows.forEach(function (r) { short[r.key] = r.n - placed.filter(function (q) { return q.key === r.key; }).length; });
    return { placed: placed, short: short };
  }
  // Seeds are scattered and vines climb: neither has a spot to measure.
  function mapped(pl) { var k = pl.look && pl.look.kind; return pl.container !== "seed" && k !== "vine" && k !== "lawn"; }


  // ---------- drawing ----------
  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function sv(tag, at, text) {
    var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.keys(at).forEach(function (k) { n.setAttribute(k, at[k]); });
    if (text !== undefined) { n.textContent = text; }
    return n;
  }
  function ft(n) { return String(Math.round(n * 10) / 10); }

  function draw(y, plants, placed) {
    var color = colors(plants);
    var S = Math.min(24, 780 / y.W), X = 14, Y = 44, H = Y + y.D * S, w = X + y.W * S + 62, h = H + 124;
    var svg = sv("svg", { viewBox: "0 0 " + ft(w) + " " + ft(h), role: "img", "aria-label": "Planting map to scale, seen from above with the house at the top" });
    function add(tag, at, text) { svg.appendChild(sv(tag, at, text)); }
    function rect(x, yy, ww, hh, fill, stroke) { add("rect", { x: X + x * S, y: Y + yy * S, width: ww * S, height: hh * S, fill: fill, stroke: stroke || "none" }); }
    function words(x, yy, text, size, bold, turn) {
      var at = { x: x, y: yy, "text-anchor": "middle", "font-size": size || 13, fill: "#15231B" };
      if (bold) { at["font-weight"] = 700; }
      if (turn) { at.transform = "rotate(-90 " + x + " " + yy + ")"; }
      add("text", at, text);
    }
    add("rect", { x: X, y: 6, width: y.W * S, height: 38, fill: "#E9E4DA" }); words(X + y.W * S / 2, 30, "HOUSE", 14, true);
    y.beds.forEach(function (b) { rect(b.x, 0, b.w, y.D, "#F1E7D8", "#8A6F4D"); });
    if (y.lawn) { rect(y.lawn.x, 0, y.lawn.w, y.D, "#D5E8CC"); words(X + (y.lawn.x + y.lawn.w / 2) * S, Y + y.D * S / 2, "Lawn stays", 13, false, y.lawn.w * S < 80); }
    y.paving.forEach(function (p) { rect(p.x, 0, p.w, y.D, "#DEDEDA"); words(X + (p.x + p.w / 2) * S, Y + y.D * S / 2, p.name, 13, false, p.w * S < 80); });
    rect(0, y.D, y.W, 26 / S, "#DEDEDA"); words(X + y.W * S / 2, H + 18, "Sidewalk");
    y.spots.forEach(function (s) {
      add("circle", { cx: X + s.x * S, cy: Y + s.y * S, r: s.w * S / 2, fill: "#fff", stroke: "#4D7A52", "stroke-width": 2, "stroke-dasharray": "5 4" });
      if (s.w * S >= 34) { words(X + s.x * S, Y + s.y * S + 4, "stays", 11); }
    });
    placed.slice().sort(function (a, b) { return a.tree - b.tree; }).forEach(function (q) {
      var cx = X + q.x * S, cy = Y + q.y * S, r = q.w * S / 2;
      if (q.tree) {
        add("circle", { cx: cx, cy: cy, r: r, fill: "none", stroke: "#1B6B43", "stroke-width": 2, "stroke-dasharray": "2 5", "stroke-linecap": "round" });
        add("circle", { cx: cx, cy: cy, r: 11, fill: "#1B6B43" });
        add("text", { x: cx, y: cy + 4.5, "text-anchor": "middle", "font-size": 13, "font-weight": 700, fill: "#fff" }, String(q.key + 1));
        return;
      }
      add("circle", { cx: cx, cy: cy, r: Math.max(2, r - 0.7), fill: color[q.key], "fill-opacity": 0.85, stroke: "#3D4F43", "stroke-width": 1 });
      if (q.w * S >= 13) { words(cx, cy + Math.min(13, q.w * S * 0.6) * 0.36, String(q.key + 1), Math.min(13, q.w * S * 0.6), true); }
      else { add("circle", { cx: cx, cy: cy, r: 1, fill: "#15231B" }); }
    });
    // Measurements along the sidewalk and down the side, then a scale bar.
    var parts = y.beds.concat(y.paving, y.lawn ? [y.lawn] : []).sort(function (a, b) { return a.x - b.x; }), dy = H + 54;
    parts.forEach(function (p) {
      var a = X + p.x * S, b = X + (p.x + p.w) * S;
      add("path", { d: "M" + ft(a) + " " + dy + "H" + ft(b) + "M" + ft(a) + " " + (dy - 5) + "v10M" + ft(b) + " " + (dy - 5) + "v10", stroke: "#15231B", fill: "none" });
      words((a + b) / 2, dy - 8, ft(p.w) + (p.w * S > 44 ? " ft" : ""), 12, true);
    });
    var sx = X + y.W * S + 14;
    add("path", { d: "M" + ft(sx) + " " + Y + "V" + ft(H) + "M" + ft(sx - 5) + " " + Y + "h10M" + ft(sx - 5) + " " + ft(H) + "h10", stroke: "#15231B", fill: "none" });
    words(sx + 24, Y + y.D * S / 2 + 4, ft(y.D) + " ft", 12, true);
    add("path", { d: "M" + X + " " + (dy + 34) + "h" + ft(10 * S) + "M" + X + " " + (dy + 29) + "v10M" + ft(X + 5 * S) + " " + (dy + 29) + "v10M" + ft(X + 10 * S) + " " + (dy + 29) + "v10", stroke: "#15231B", "stroke-width": 2, fill: "none" });
    ["0", "5", "10 ft"].forEach(function (t, i) { words(X + i * 5 * S + (i === 2 ? 6 : i === 0 ? 4 : 0), dy + 54, t, 12); });
    return svg;
  }

  // The map with its legend and the exact spots.
  function show(box, m, plants) {
    var color = colors(plants), y = yard(m), out = place(y, plants), count = {}, wrap = el("div", null, "pm-scroll"), legend = el("ul", null, "pm-legend"), table = el("table", null, "pl-table"), body = el("tbody"), more = el("details", null, "pg-more");
    out.placed.forEach(function (q) { count[q.key] = (count[q.key] || 0) + 1; });
    wrap.appendChild(draw(y, plants, out.placed)); box.appendChild(wrap);
    plants.forEach(function (pl, i) {
      var li = el("li"), key = el("span", String(i + 1), "pm-key"), txt = el("div"), n = count[i] || 0, tree = pl.look && pl.look.kind === "tree";
      key.style.background = tree ? "#1B6B43" : color[i]; if (tree) { key.style.color = "#fff"; }
      li.appendChild(key); li.appendChild(txt);
      txt.appendChild(el("strong", mapped(pl) ? n + " × " + pl.name : pl.name));
      txt.appendChild(el("span", !mapped(pl) ? (pl.container === "seed" ? "Scatter the seed in the gaps. Not on the map." : "Not on the map. Plant it " + (pl.where || "where the plan says") + ".")
        : tree ? "Trunk at the green dot. The dotted ring is its full-grown width, " + ft(pl.mature_width_ft) + " ft." : ft(pl.spacing_ft || pl.mature_width_ft) + " ft apart, center to center"));
      if (out.short[i] > 0) { txt.appendChild(el("span", "Room for " + n + " of the " + pl.quantity + " on your list, so buy " + n + ".", "pl-warn")); }
      legend.appendChild(li);
    });
    box.appendChild(legend);
    var head = el("tr"), th = el("thead");
    ["Plant", "From the left edge", "From the house"].forEach(function (t) { head.appendChild(el("th", t)); });
    th.appendChild(head); table.appendChild(th); table.appendChild(body);
    out.placed.slice().sort(function (a, b) { return (a.key - b.key) || (a.x - b.x) || (a.y - b.y); }).forEach(function (q) {
      var tr = el("tr"); [(q.key + 1) + ". " + plants[q.key].name, ft(q.x) + " ft", ft(q.y) + " ft"].forEach(function (t) { tr.appendChild(el("td", t)); }); body.appendChild(tr);
    });
    more.appendChild(el("summary", "Exact spot for every plant")); more.appendChild(table); box.appendChild(more);
    box.appendChild(el("p", "Drawn to scale from your measurements, seen from above. The left edge is your left when you stand on the sidewalk and look at the house. Circles show full-grown width, and each spot is the plant's center. " +
      "It is a suggested layout for a straight yard, not a survey or a construction plan. Where beds are full, plants sit a little closer or lean over an edge. The groups can sit differently than in the picture. Set the pots out and adjust before you dig, and call 811 first.", "pl-fine"));
  }

  // ---------- the measurements ----------
  function key(id) { return "yv_yard_" + id; }
  function saved(id) {
    try { var m = JSON.parse(localStorage.getItem(key(id))); return m && m.drive && m.walk && m.lawn && !problem(m) ? m : null; } catch (e) { return null; }
  }
  function form(m, done) {
    var f = el("form", null, "pm-form"), err = el("p", null, "form-status error"), spots = el("div", null, "pm-spots"), grid = el("div", null, "pm-grid"), f2 = {};
    m = m || { width: "", depth: "", drive: { side: "left", width: "" }, walk: { on: false, left: "", width: "" }, lawn: { width: 0 }, spots: [] };
    function number(name, label, value, hint) {
      var l = el("label"), i = el("input"); i.type = "number"; i.step = "0.5"; i.min = "0"; i.inputMode = "decimal"; i.value = value;
      l.appendChild(el("span", label)); l.appendChild(i); if (hint) { l.appendChild(el("small", hint)); } f2[name] = i; return l;
    }
    function choice(name, label, options, value) {
      var l = el("label"), s = el("select"); options.forEach(function (o) { var x = el("option", o[1]); x.value = o[0]; s.appendChild(x); }); s.value = value;
      l.appendChild(el("span", label)); l.appendChild(s); f2[name] = s; s.addEventListener("change", sync); return l;
    }
    [number("width", "1. Yard width, in ft", m.width, "Along the sidewalk, with the driveway"), number("depth", "2. House to sidewalk, in ft", m.depth, "Straight out from the front wall"),
     choice("side", "3. Driveway", [["left", "On the left"], ["right", "On the right"], ["none", "None in this yard"]], m.drive.side), number("dw", "Driveway width, in ft", m.drive.width),
     choice("walk", "4. Walk from the sidewalk to the door", [["no", "None"], ["yes", "Yes, there is or will be one"]], m.walk.on ? "yes" : "no"), number("wl", "Left edge to the walk, in ft", m.walk.left), number("ww", "Walk width, in ft", m.walk.width),
     number("lawn", "5. Lawn that stays, width in ft", m.lawn.width, "0 if all of it goes")].forEach(function (n) { grid.appendChild(n); });
    function sync() { f2.dw.parentNode.hidden = f2.side.value === "none"; f2.wl.parentNode.hidden = f2.ww.parentNode.hidden = f2.walk.value === "no"; }
    function spot(s) {
      var r = el("div", null, "pm-spot"), inputs = [["From the left edge, ft", s.x], ["From the house, ft", s.y], ["Width, ft", s.w]].map(function (d) {
        var l = el("label"), i = el("input"); i.type = "number"; i.step = "0.5"; i.min = "0"; i.value = d[1]; l.appendChild(el("span", d[0])); l.appendChild(i); r.appendChild(l); return i;
      }), x = el("button", "Remove", "sh-btn");
      x.type = "button"; x.addEventListener("click", function () { r.remove(); }); r.appendChild(x); r.read = function () { return { x: val(inputs[0]), y: val(inputs[1]), w: val(inputs[2]) }; };
      spots.appendChild(r);
    }
    function val(i) { return i.value.trim() === "" ? NaN : Number(i.value); }
    (m.spots || []).forEach(spot);
    var add = el("button", "+ Something else that stays (tree, shrub, patio)", "sh-btn"), go = el("button", "Draw my map", "primary");
    add.type = "button"; add.addEventListener("click", function () { if (spots.children.length < 8) { spot({ x: "", y: "", w: "" }); } });
    go.type = "submit"; err.setAttribute("role", "alert");
    [grid, spots, add, err, go].forEach(function (n) { f.appendChild(n); });
    f.addEventListener("submit", function (e) {
      e.preventDefault();
      var on = f2.walk.value === "yes", got = { width: val(f2.width), depth: val(f2.depth), drive: { side: f2.side.value, width: f2.side.value === "none" ? 0 : val(f2.dw) },
        walk: { on: on, left: on ? val(f2.wl) : 0, width: on ? val(f2.ww) : 0 }, lawn: { width: f2.lawn.value.trim() === "" ? 0 : val(f2.lawn) }, spots: Array.prototype.map.call(spots.children, function (r) { return r.read(); }) };
      err.textContent = problem(got);
      if (!err.textContent) { done(got); }
    });
    f.addEventListener("input", function () { err.textContent = ""; });
    sync();
    return f;
  }

  // The plan's quantities follow the measured beds, so the page loads again with their size.
  function beds(id) { var m = saved(id); return m ? yard(m).sqft : 0; }
  function mount(box, p, sample) {
    var plants = (p.shopping && p.shopping.plants) || [], m = sample ? p.yard : saved(p.id);
    if (sample) {
      box.appendChild(el("p", "In your own plan you type a few tape measurements, and the map is drawn from them. This one uses made-up measurements.", "pg-progress"));
    } else if (!m) {
      box.appendChild(el("p", "Take a tape measure outside for ten minutes. A few measurements give you a map to scale, with a spot for every plant. Your shopping list then follows your real bed size.", "pg-progress"));
    }
    if (m) { show(box, m, plants); }
    if (sample) { return; }
    var f = form(m, function (got) {
      try { localStorage.setItem(key(p.id), JSON.stringify(got)); sessionStorage.setItem("yv_to_map", "1"); } catch (e) { f.querySelector(".form-status").textContent = "This browser doesn't let us keep your measurements. Try a normal window, not a private one."; return; }
      window.location.reload();
    });
    if (m) { var d = el("details", null, "pg-more pm-change"); d.appendChild(el("summary", "Change my measurements")); d.appendChild(f); box.appendChild(d); } else { box.appendChild(f); }
    try { if (sessionStorage.getItem("yv_to_map")) { sessionStorage.removeItem("yv_to_map"); setTimeout(function () { box.parentNode.scrollIntoView(); }, 0); } } catch (e) { /* stay at the top */ }
  }

  window.YardVizMap = { yard: yard, problem: problem, place: place, mapped: mapped, show: show, mount: mount, beds: beds };
})();
