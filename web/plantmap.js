// The planting map on the printable plan (ADR-0062). Every distance comes from the homeowner's tape measure. The design
// picture only says where each kind of plant goes, as closely as the spacing allows.
// Plain geometry in feet: x runs from the left edge of the yard as seen from the street, y from the house to the sidewalk.
(function () {
  "use strict";
  var GRID = 0.5, HOUSE_GAP = 0.5, SIDEWALK = 5;      // feet; the sidewalk's width matters only for a planting strip beyond it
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

  // The measurements as rectangles. m: {width, depth, drive: {side, width}, walk: {on, left, width}, lawn: {width}, strip: {depth}, spots: [{x, y, w}]}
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
    beds.forEach(function (b) { b.y = 0; b.h = D; });
    // The strip between the sidewalk and the street runs past the walk, but not across the driveway.
    var strip = m.strip && m.strip.depth > 0 ? m.strip.depth : 0;
    if (strip) { beds.push({ x: dw && m.drive.side === "left" ? dw : 0, w: W - dw, y: D + SIDEWALK, h: strip, strip: true }); }
    var spots = m.spots || [];
    var taken = spots.reduce(function (t, s) { return t + Math.PI * s.w * s.w / 4; }, 0), all = beds.reduce(function (t, b) { return t + b.w * b.h; }, 0);
    return { W: W, D: D, paving: paving, beds: beds, lawn: lawn, strip: strip, spots: spots, sqft: Math.round(Math.max(all * 0.3, all - taken)) };
  }

  // What is wrong with the measurements, in words for the homeowner. "" when they fit together.
  function problem(m) {
    function ok(n, lo, hi) { return typeof n === "number" && isFinite(n) && n >= lo && n <= hi; }
    // An empty box first, by its name.
    var empty = [[m.width, "your yard's width"], [m.depth, "the distance from the house to the sidewalk"], [m.drive.side === "none" ? 0 : m.drive.width, "the driveway's width"],
      [m.walk.on ? m.walk.left : 0, "the distance from the left edge of the yard to the walk"], [m.walk.on ? m.walk.width : 0, "the walk's width"]].filter(function (e) { return typeof e[0] !== "number" || isNaN(e[0]); })[0];
    if (empty) { return "Type " + empty[1] + ", in feet."; }
    if (!ok(m.width, 10, 200)) { return "Yard width should be between 10 and 200 ft."; }
    if (!ok(m.depth, 5, 100)) { return "The distance from the house to the sidewalk should be between 5 and 100 ft."; }
    if (m.drive.side !== "none" && m.drive.width >= m.width) { return "The driveway (" + ft(m.drive.width) + " ft) is as wide as the yard (" + ft(m.width) + " ft) or wider. The yard's width includes the driveway."; }
    if (m.drive.side !== "none" && m.drive.width > m.width - 3) { return "The driveway leaves less than 3 ft of yard next to it. Check both widths."; }
    if (m.drive.side !== "none" && !ok(m.drive.width, 6, 200)) { return "The driveway should be at least 6 ft wide."; }
    if (m.walk.on && (!ok(m.walk.width, 1, 20) || !ok(m.walk.left, 0, m.width - m.walk.width))) { return "The walk doesn't fit in the yard. Check its width and its distance from the left edge."; }
    if (!ok(m.lawn.width, 0, m.width)) { return "The lawn that stays can't be wider than the yard."; }
    if (m.strip && !ok(m.strip.depth, 0, 20)) { return "The strip by the street should be between 0 and 20 ft deep."; }
    if (m.strip && m.strip.depth > 0 && m.strip.depth < 1) { return "A strip under 1 ft is too narrow for plants. Type 0."; }
    if ((m.spots || []).some(function (s) { return !ok(s.x, 0, m.width) || !ok(s.y, 0, m.depth + (m.strip && m.strip.depth ? SIDEWALK + m.strip.depth : 0)) || !ok(s.w, 0.5, 60); })) { return "Something that stays is outside the yard. Check its distances."; }
    return yard(m).beds.some(function (b) { return !b.strip; }) ? "" : "There's no room left for beds. Check the widths.";
  }

  // Where the plan says a plant goes, as a share of the depth and a side.
  function wish(pl, tall) {
    var t = String(pl.where || "").toLowerCase(), y = tall;
    if (/sidewalk|street|curb|front edge|front of|, front|border/.test(t)) { y = 0.85; }
    if (/house|window|foundation|wall|porch|entry|door|, back|behind|back of/.test(t)) { y = 0.18; }
    return { y: y, strip: /(parkway|strip)[^.;]*(street|curb|sidewalk)|(street|curb|parkway) strip/.test(t), by: /driveway/.test(t) ? "Driveway" : /walk|path/.test(t) && !/sidewalk/.test(t) ? "Walk" : "" };
  }

  // Built things the picture can show, how they are asked for, and the widest that is drawn.
  var BUILT = { fountain: { name: "Fountain", feature: "fountain", most: 6 }, seat_wall: { name: "Stone seat wall", feature: "seat_walls", most: 16 }, patio: { name: "Patio", feature: "patio_seating", most: 14 }, fire_pit: { name: "Fire pit", feature: "fire_pit", most: 6 } };
  // From a point to something that stays or is built. A wall is as long as its half on each side.
  function off(p, s) { return dist(p, s.half ? { x: clamp(p.x, s.x - s.half, s.x + s.half), y: s.y } : s); }

  // Where the design picture shows each plant, in feet of this yard. seen: boxes 0-1000 across, [top, left, bottom, right], read from the
  // picture once: {things: [{kind, name, box}], size}. A door is about 7 ft high, which gives the scale and the eye's height, and the
  // ground between the house and the sidewalk is stretched to the measured depth. null when the picture doesn't show enough.
  function fromPicture(y, plants, seen) {
    var size = seen && seen.size, W = size ? Number(size[0]) : 0, H = size ? Number(size[1]) : 0, things = seen && Array.isArray(seen.things) ? seen.things : [];
    if (!(W > 0 && H > 0)) { return null; }
    things = things.filter(function (t) { return t && Array.isArray(t.box) && t.box.length === 4 && t.box[2] > t.box[0] && t.box[3] > t.box[1]; }).map(function (t) {
      return { kind: t.kind, name: t.name, ends: Array.isArray(t.ends) && t.ends.length === 2 ? [t.ends[0] / 1000 * H, t.ends[1] / 1000 * H] : null, top: t.box[0] / 1000 * H, bottom: t.box[2] / 1000 * H, x: (t.box[1] + t.box[3]) / 2000 * W, wide: (t.box[3] - t.box[1]) / 1000 * W }; });
    function one(kind) { return things.filter(function (t) { return t.kind === kind; }).sort(function (a, b) { return b.wide * (b.bottom - b.top) - a.wide * (a.bottom - a.top); })[0]; }
    var garage = one("garage_door"), door = one("front_door"), side = one("sidewalk"), curb = one("curb"), walk = one("walk"), ruler = garage || door;
    if (!ruler) { return null; }
    var foot = ruler.bottom, perFt = (ruler.bottom - ruler.top) / 7, eye = foot - 5.2 * perFt;
    // Plants can hide the sidewalk. Then the curb tells how far the house is, or without one a usual phone lens, and so where the measured depth ends in the picture.
    var far = 0.75 * Math.max(W, H) / perFt, street = y.D + SIDEWALK + (y.strip || 0), rise = curb ? (curb.top - eye) / (foot - eye) : 0;
    if (rise > 1.2) { far = clamp(street * rise / (rise - 1), far * 0.6, far * 1.4); }
    function row(feet) { return eye + (foot - eye) * far / Math.max(far - feet, far * 0.15); }
    if (!side || side.top - foot < 0.03 * H) { side = { top: row(y.D), bottom: row(y.D + SIDEWALK), x: W / 2, wide: W, ends: null }; }
    // A picture taken from the side has a slanting sidewalk: ends are the heights of its near edge at the box's left and right.
    function near(x) { var e = side.ends; return e ? Math.max(foot + 0.02 * H, e[0] + (e[1] - e[0]) * clamp((x - side.x) / side.wide + 0.5, 0, 1)) : side.top; }
    var edge = near(W / 2);
    function scale(row) { return perFt * (row - eye) / (foot - eye); }
    function across(x, row) { return (x - W / 2) / scale(row); }
    function away(row, x) { var end = near(x); row = clamp(row, foot, end); return y.D * (1 / (foot - eye) - 1 / (row - eye)) / (1 / (foot - eye) - 1 / (end - eye)); }
    var path = y.paving.filter(function (v) { return v.name === "Walk"; })[0], drive = y.paving.filter(function (v) { return v.name === "Driveway"; })[0];
    // Left and right are counted from the walk, else from the garage: both are in the picture and in the measurements.
    // A walk box much wider than the measured walk has a branch to the driveway in it. Then only its edge away from the driveway counts.
    if (path && walk) {
      var px = scale(Math.max(walk.bottom, foot)) * path.w, over = walk.wide / px;
      if (over > 1.6 && !drive) { walk = null; }
      else if (over > 1.6) { walk = { bottom: walk.bottom, x: walk.x + (drive.x ? -1 : 1) * (walk.wide - px) / 2 }; }
    }
    var shift = path && walk ? path.x + path.w / 2 - across(walk.x, clamp(walk.bottom, foot, edge)) : path && door ? path.x + path.w / 2 - across(door.x, Math.max(door.bottom, eye + (foot - eye) / 2))
      : drive && garage ? drive.x + drive.w / 2 - across(garage.x, garage.bottom) : y.W / 2;
    function spot(x, bottom, w) {
      var row = Math.max(bottom, foot), out = { x: across(x, row) + shift }, beyond = side.ends ? near(x) + (side.bottom - side.top) * 0.35 : side.bottom, end = curb && curb.top > beyond ? curb.top : beyond + (side.bottom - side.top) * 2;
      if (row > (near(x) + beyond) / 2 && y.strip) { out.y = y.D + SIDEWALK + y.strip * clamp((row - beyond) / (end - beyond), 0, 1) - w * 0.4; out.y = Math.max(out.y, y.D + SIDEWALK); out.strip = true; }
      else { out.y = Math.max(0, away(row, x) - w * 0.4); }
      return out;
    }
    var spots = plants.map(function (pl) {
      var tree = pl.look && pl.look.kind === "tree", w = pl.container === "seed" ? 2.5 : Number(pl.mature_width_ft) || 2, out = [];
      things.filter(function (t) { return t.kind === "plant" && t.name === pl.name; }).forEach(function (t) {
        // Much taller than this plant gets: an old shrub that was taken for it. A low drift looks tall because it runs back, so low plants aren't checked.
        var tall = pl.look && pl.look.height; if (tall >= 3 && (t.bottom - t.top) / scale(Math.max(t.bottom, foot)) > tall * 1.8 + 1) { return; }
        // A drift of the same plant is one box: a spot for every plant that would stand in it.
        var n = tree ? 1 : clamp(Math.round(t.wide / scale(Math.max(t.bottom, foot)) / w), 1, 6);
        for (var i = 0; i < n; i += 1) { out.push(spot(t.x + t.wide * ((i + 0.5) / n - 0.5), t.bottom, tree ? 0 : w)); }
      });
      // Next door, or on the other side of the driveway, where the form has no bed.
      return out.filter(function (o) { var on = drive && o.x > drive.x + (drive.x ? 2 : -1) && o.x < drive.x + drive.w - (drive.x ? -1 : 2); return o.x > -2 && o.x < y.W + 2 && !on; }).map(function (o) { o.x = clamp(o.x, 0, y.W); return o; });
    });
    // What gets built takes ground too. Walls are drawn along the sidewalk, 1.5 ft deep. Nothing is built across the walk or the driveway: it moves into the nearest bed and gets shorter if it has to.
    function settle(o) {
      var bed = y.beds.filter(function (b) { return !b.strip && b.w >= 2.5; }).sort(function (a, b) { return gap(o, a) - gap(o, b); })[0]; if (!bed || gap(o, bed) > 4) { return null; }
      if (o.half) { o.half = Math.min(o.half, bed.w / 2 - 0.75); } else { o.w = Math.min(o.w, bed.w, bed.h); }
      var half = o.w / 2 + (o.half || 0); o.x = clamp(o.x, bed.x + half, bed.x + bed.w - half); o.y = clamp(o.y, bed.y + o.w / 2, bed.y + bed.h - o.w / 2);
      return y.spots.some(function (s) { return dist(o, s) < (s.w + o.w) / 2 - 0.5 && s.kind === "flat"; }) ? null : o;      // typed in as something that stays: drawn once
    }
    function gap(o, b) { return Math.max(0, b.x - o.x, o.x - b.x - b.w) + Math.max(0, b.y - o.y, o.y - b.y - b.h); }
    var built = things.filter(function (t) { return BUILT[t.kind]; }).map(function (t) {
      var most = BUILT[t.kind].most, wide = clamp(t.wide / scale(Math.max(t.bottom, foot)), 2, most), o = spot(t.x, t.bottom, t.kind === "seat_wall" ? 1.5 : wide);
      return t.kind === "seat_wall" ? { kind: t.kind, x: o.x, y: o.y, w: 1.5, half: Math.max(0, wide / 2 - 0.75) } : { kind: t.kind, x: o.x, y: o.y, w: wide };
    }).filter(function (o) { return o.y <= y.D; }).map(settle).filter(Boolean).slice(0, 6);
    return { spots: spots, built: built, rocks: things.filter(function (t) { return t.kind === "boulder"; }).map(function (t) { return spot(t.x, t.bottom, 1); }), found: spots.filter(function (l) { return l.length; }).length };
  }

  // Puts every plant in a bed. Largest first, in groups, never on top of each other: `apart` is the share of full width kept between centers.
  // If some don't fit, packs them tighter instead of in their favorite places, and keeps the better of the two.
  function place(y, plants, shown) {
    var left = function (o) { return Object.keys(o.short).reduce(function (n, k) { return n + o.short[k]; }, 0); };
    var best = null, small = y.sqft < 1500;                     // a large yard has room, and trying again takes longer there
    // With a picture, every spot in it is kept first, then only two and one of each kind, before leaving plants out.
    var tries = shown ? [40, 2, 1].reduce(function (all, hold) { return all.concat((small ? [0.5, 1, 2, 4, 8] : [1, 4]).map(function (hug) { return [3, hold, hug]; }), [[-1, hold, 0]]); }, [])
      : (small ? [3, 6, 1.5, -1, 0] : [3, -1, 0]).map(function (pull) { return [pull, 0, 0]; });
    tries.some(function (t) {
      var out = arrange(y, plants, t[0], shown, t[1], t[2]);
      if (!best || left(out) < left(best)) { best = out; }
      return !left(best);
    });
    return best;
  }
  // pull: how strongly a group stays together. -1 packs them tight, 0 packs them tight even behind a tree.
  function arrange(y, plants, pull, shown, hold, hug) {
    var placed = [], short = {}, rows = plants.map(function (pl, i) { return { pl: pl, key: i, w: Number(pl.mature_width_ft) || 2, n: Number(pl.quantity) || 0, h: (pl.look && pl.look.height) || 2, tree: !!(pl.look && pl.look.kind === "tree") }; })
      .filter(function (r) { return mapped(r.pl); });
    var most = Math.max.apply(null, rows.filter(function (r) { return !r.tree; }).map(function (r) { return r.h; }).concat([1]));
    var points = [];
    y.beds.forEach(function (b, k) {
      for (var i = 0; b.x + i * GRID <= b.x + b.w; i += 1) { for (var j = 0; j * GRID <= b.h; j += 1) { points.push({ x: b.x + i * GRID, y: b.y + j * GRID, bed: k }); } }
    });
    function free(p, r, edge, apart) {
      var b = y.beds[p.bed], keep = r.tree ? Math.min(3, b.w / 2 - 0.25) : Math.max(r.w * edge, b.w > r.w ? r.w / 2 - 1 : 0);       // never more than a foot over the walk
      if (p.x - b.x < keep - 1e-6 || b.x + b.w - p.x < keep - 1e-6 || b.y + b.h - p.y < Math.min(keep, b.h / 2) - (b.strip ? GRID / 2 : 0) - 1e-6) { return false; }
      if (b.strip && (r.tree || r.h > 3 || p.y - b.y < Math.min(keep, b.h / 2) - GRID / 2 - 1e-6)) { return false; }      // low plants only: drivers have to see over them
      if (!b.strip && p.y < (r.tree ? Math.min(r.w / 2, y.D / 2) : Math.max(r.w / 2, HOUSE_GAP)) - 1e-6) { return false; }
      if (y.spots.some(function (s) { return off(p, s) < s.w / 2 + (r.tree ? 2 : r.w * edge) - 1e-6; })) { return false; }
      // A plant in front of a fountain or a wall would hide it: only low ones may stand there.
      if (!r.tree && r.h > 2.5 && y.spots.some(function (s) { return BUILT[s.kind] && p.y > s.y && p.y - s.y < s.w / 2 + r.w / 2 + r.h * 0.6 && Math.abs(p.x - s.x) < (s.half || 0) + s.w / 2 + r.w * 0.4; })) { return false; }
      return placed.every(function (q) {
        if (q.tree !== r.tree) { return dist(p, q) >= 1.5 + (q.tree ? r.w : q.w) / 2 - 1e-6; }        // small plants grow under a tree, clear of the trunk
        return dist(p, q) >= (q.w + r.w) / 2 * apart - 1e-6;
      });
    }
    // Which side of the walk: a kind that the picture has on one side stays there while there is room.
    var middle = y.paving.filter(function (v) { return v.name === "Walk"; })[0];
    function side(p) { return !middle || p.y > y.D ? 0 : p.x < middle.x + middle.w / 2 ? 1 : 2; }
    // How many neighbors and edges a plant would just touch there: snug spots leave more room for the others.
    function touching(p, r) {
      var b = y.beds[p.bed], n = [p.x - b.x, b.x + b.w - p.x, p.y - b.y, b.y + b.h - p.y].filter(function (e) { return e < r.w / 2 + 0.5; }).length;
      return n + placed.filter(function (q) { return !q.tree && dist(p, q) < (q.w + r.w) / 2 + 0.5; }).length;
    }
    rows.sort(function (a, b) { return (b.tree - a.tree) || (b.w - a.w) || (a.key - b.key); });
    // The picture comes first: one plant at every spot where it shows that plant, trees before the rest.
    if (shown) {
      // Every kind gets its first spot before any kind gets its second.
      for (var turn = 0; turn < Math.min(hold, 40); turn += 1) { rows.forEach(function (r) {
        (turn < r.n ? (shown.spots[r.key] || []).slice(turn, turn + 1) : []).forEach(function (t) {
          var best = null, low = r.tree ? 1e9 : Math.max(4, r.w);       // farther away it wouldn't be that spot anymore
          points.forEach(function (p) { var d = dist(p, t); if (d < low - 1e-9 && !!y.beds[p.bed].strip === !!t.strip && free(p, r, 0.4, 1)) { low = d; best = p; } });
          if (best) { placed.push({ x: best.x, y: best.y, w: r.w, key: r.key, tree: r.tree, bed: best.bed, shown: true }); }
        });
      }); }
    }
    // What the picture shows gets its room before what it doesn't.
    if (shown) { var unseen = function (r) { return !r.tree && !(shown.spots[r.key] || []).length ? 1 : 0; }; rows.sort(function (a, b) { return (unseen(a) - unseen(b)) || (b.tree - a.tree) || (b.w - a.w) || (a.key - b.key); }); }
    // First at full spacing inside the beds. What's left may lean over an edge or touch a neighbor early, down to 85% of the spacing.
    [[0.5, 1], [0.4, 0.92], [0.3, 0.85]].forEach(function (pass) {
      rows.forEach(function (r) {
        var goal = wish(r.pl, r.tree ? 0.4 : 0.8 - 0.6 * r.h / most), near = y.paving.filter(function (p) { return p.name === goal.by; })[0];
        // The picture shows other plants but not this one: it goes to the back, out of the way of what the picture shows.
        if (shown && shown.found > 1 && !(shown.spots[r.key] || []).length && !goal.strip) { goal.y = 0.1; near = null; }
        var trees = placed.filter(function (q) { return q.tree; }), open = points, group = [], mine = shown && shown.spots[r.key] && shown.spots[r.key].length ? shown.spots[r.key] : null, size = r.w >= 5 ? 3 : r.w >= 3 ? 5 : 7;
        while (placed.filter(function (q) { return q.key === r.key; }).length < r.n) {
          open = open.filter(function (p) { return free(p, r, pass[0], pass[1]); });
          if (!open.length) { break; }
          if (group.length >= size) { group = []; }
          var others = placed.filter(function (q) { return q.key === r.key && group.indexOf(q) < 0; }), best = null, low = Infinity;
          open.forEach(function (p) {
            var s = 1.2 * Math.abs(p.y - (goal.strip && y.strip ? y.D + SIDEWALK + y.strip / 2 : goal.y * y.D));
            if (r.tree) { s += 1.5 * Math.max(0, r.w / 2 - p.x, r.w / 2 - (y.W - p.x)); }            // its crown stays over your own yard
            if (near) { s += 0.6 * Math.max(0, near.x - p.x, p.x - near.x - near.w); }
            if (mine && pull > 0) { s = Math.min.apply(null, mine.map(function (q) { return dist(p, q) + (side(p) === side(q) ? 0 : 6); })) - touching(p, r) * hug; }      // the rest of a kind stays close to where the picture has it
            else if (pull <= 0) { s = p.y - y.beds[p.bed].y + 0.35 * (p.x - y.beds[p.bed].x) + 40 * p.bed; }
            else if (group.length) { s = pull * Math.min.apply(null, group.map(function (q) { return dist(p, q); })) + 0.3 * s; }
            else if (others.length) { s -= 0.8 * Math.min(12, Math.min.apply(null, others.map(function (q) { return dist(p, q); }))); }
            if (pull !== 0 && !r.tree && r.h < 8 && trees.some(function (q) { return Math.abs(p.x - q.x) < 4.5 && q.y - p.y > 1.5 && q.y - p.y < 9; })) { s += 14; }     // it would be hidden behind the drawn crown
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

  // What the plan says is on the ground, for the texture. Only a picture: nothing is worked out from it.
  function says(p) { var a = p.analysis || {}; return (a.materials || []).concat(((p.shopping || {}).materials || []).map(function (m) { return m.item; }), (a.zones || []).map(function (z) { return z.design; })).join(". ").toLowerCase(); }
  function bedGround(t) {
    if (/granite mulch/.test(t) && !/bark|wood chip/.test(t)) { return "granite"; }
    t = t.split(/[.;] /).filter(function (s) { return !/fountain|basin|water feature/.test(s); }).join(". ").replace(/(gravel|granite|rock|stone) mulch/g, "$1");       // the rock in a fountain isn't the bed's ground
    return /mulch|wood chip|bark/.test(t) ? "mulch" : /(dark|black|charcoal|gray|grey)[^.,]{0,20}(gravel|rock|stone)/.test(t) ? "dark" : /gravel|pebble|river rock/.test(t) ? "gravel" : /decomposed granite/.test(t) ? "granite" : "mulch";
  }
  function walkGround(t, asked) { return !asked ? "concrete" : /flagstone|natural stone/.test(t) ? "stone" : /stepping|stepper/.test(t) ? "stepping" : /paver/.test(t) ? "paver" : /decomposed granite/.test(t) ? "granite" : /gravel/.test(t) ? "gravel" : "concrete"; }
  var GROUND_NAMES = { mulch: "Bark mulch", dark: "Dark gravel", gravel: "Gravel", granite: "Decomposed granite", concrete: "Concrete", stone: "Flagstone", paver: "Pavers", stepping: "Stepping stones" };
  function has(p, feature) { return ((p.prefs || {}).features || []).indexOf(feature) >= 0 && ((p.estimate || {}).features_out || []).indexOf(feature) < 0; }

  // Extras the plan asks for, set where there is room: lights beside the walk, boulders in the widest gaps left between the plants.
  function extras(y, placed, p, shown) {
    var out = { lights: [], boulders: [] }, walk = y.paving.filter(function (v) { return v.name === "Walk"; })[0], t = says(p);
    if (has(p, "lighting") && walk) { [0.2, 0.5, 0.8].forEach(function (k) { [walk.x - 0.4, walk.x + walk.w + 0.4].forEach(function (x) { if (y.beds.some(function (b) { return x > b.x && x < b.x + b.w; })) { out.lights.push({ x: x, y: y.D * k }); } }); }); }
    var rocks = (shown && shown.rocks) || [];
    if (/boulder/.test(t) || rocks.length) {
      for (var n = 0; n < (rocks.length ? Math.min(5, rocks.length) : 3); n += 1) {
        var best = null, room = 0;
        y.beds.forEach(function (b) { for (var x = b.x + 1; x <= b.x + b.w - 1; x += 0.5) { for (var v = b.y + 1.5; v <= b.y + b.h - 1; v += 0.5) {
          var at = { x: x, y: v }, free = Math.min(x - b.x, b.x + b.w - x, b.y + b.h - v);
          placed.forEach(function (q) { free = Math.min(free, dist(at, q) - (q.tree ? 1 : q.w / 2)); }); y.spots.forEach(function (s) { free = Math.min(free, off(at, s) - s.w / 2); }); out.boulders.forEach(function (o) { free = Math.min(free, dist(at, o) - (rocks.length ? o.w / 2 : 5)); });
          if (rocks.length) { if (free >= 0.8) { free = Math.min(free, 1.5); var near = 100 - dist(at, rocks[n]); if (near > room) { room = near; best = at; at.w = free * 2; } } }      // where the picture has one
          else if (free > room) { room = free; best = at; at.w = Math.min(3, room * 2); }
        } } });
        if (!best || room < 0.8) { break; }
        out.boulders.push({ x: best.x, y: best.y, w: best.w });
      }
    }
    return out;
  }

  var serial = 0, TREE_FT = 9;           // wider trees are drawn at this width, or they would hide the yard; a dotted ring shows the rest
  function art(pl, i) { return window.YardVizPics.plant(pl.look, pl.name + i); }
  // How tall a plant is drawn against its width, from its real height and kept readable.
  function lift(pl, a) { var h = pl.look && pl.look.height, w = Number(pl.mature_width_ft) || 2; return h ? clamp(h / w * 100 / a.height, 0.62, 1.3) : 1; }

  // The illustrated map: the ground seen from above and to scale, the house and the plants standing on it as you see them from the street.
  // size: how wide a plant is drawn, when that isn't its full-grown width (ADR-0072).
  function picture(y, plants, placed, p, more, shown, size) {
    var Pics = window.YardVizPics, id = "pm" + (serial += 1), t = says(p), S = 760 / y.W, X = 74, Y = 158, H = Y + y.D * S, walkway = y.strip ? SIDEWALK * S : 34, B = H + (y.strip ? walkway + y.strip * S - 22 : 0), w = X + 760 + 26, h = B + 134;      // B: where the lines below the map are counted from
    var svg = sv("svg", { viewBox: "0 0 " + ft(w) + " " + ft(h), role: "img", "aria-label": "Illustrated planting map to scale: the house at the top, the sidewalk at the bottom, and every plant at its spot" }); svg.at = { x: X, s: S };
    var bed = bedGround(t), walk = walkGround(t, has(p, "path_walkway")), defs = '<clipPath id="' + id + 'yard"><rect x="' + X + '" y="' + Y + '" width="760" height="' + ft(y.D * S) + '"/></clipPath>', rings = "", under = "", over = "", drawn = plants.map(art), tags = [];
    function fill(kind) { return "url(#" + id + kind + ")"; }
    ["lawn", "concrete", bed, walk].filter(function (k, i, all) { return all.indexOf(k) === i && ["stone", "paver", "stepping"].indexOf(k) < 0; }).forEach(function (k) { defs += Pics.ground(k, id + k); });
    plants.forEach(function (pl, i) { if (mapped(pl)) { defs += '<g id="' + id + "p" + i + '">' + drawn[i].markup + "</g>"; } });
    function rect(x, v, rw, rh, f, extra) { under += '<rect x="' + ft(X + x * S) + '" y="' + ft(Y + v * S) + '" width="' + ft(rw * S) + '" height="' + ft(rh * S) + '" fill="' + f + '"' + (extra || "") + "/>"; }
    var drive = y.paving.filter(function (v) { return v.name === "Driveway"; })[0], path = y.paving.filter(function (v) { return v.name === "Walk"; })[0];
    y.beds.forEach(function (b) { rect(b.x, b.y, b.w, b.h, fill(bed), ' stroke="#4A3828" stroke-width="2.5"'); });
    if (y.lawn) { rect(y.lawn.x, 0, y.lawn.w, y.D, fill("lawn")); }
    if (drive) {
      rect(drive.x, 0, drive.w, y.D, fill("concrete"), ' stroke="#9A9A94"');
      under += '<path d="M' + ft(X + (drive.x + drive.w / 2) * S) + " " + Y + "V" + ft(H) + [1, 2, 3].filter(function (k) { return k * 10 < y.D; }).map(function (k) { return "M" + ft(X + drive.x * S) + " " + ft(Y + k * 10 * S) + "h" + ft(drive.w * S); }).join("") + '" stroke="#A9A9A3" stroke-width="1.5"/>';
    }
    if (path) {
      if (walk === "stone" || walk === "paver") { under += Pics.paving(walk, X + path.x * S, Y, path.w * S, y.D * S); }
      else if (walk === "stepping") { rect(path.x, 0, path.w, y.D, fill(bed)); under += Pics.stepping(X + path.x * S, Y, path.w * S, y.D * S); }
      else { rect(path.x, 0, path.w, y.D, fill(walk)); }
      if (walk !== "stepping") { rect(path.x, 0, path.w, y.D, "none", ' stroke="#6E5B45" stroke-width="2.5"'); }
    }
    under += '<rect x="' + X + '" y="' + ft(H) + '" width="760" height="' + ft(walkway) + '" fill="' + fill("concrete") + '" stroke="#8B8B85" stroke-width="1.5"/>';
    for (var s = 1; s * 5 < y.W; s += 1) { under += '<path d="M' + ft(X + s * 5 * S) + " " + ft(H) + "v" + ft(walkway) + '" stroke="#9A9A94" stroke-width="1.5"/>'; }
    if (y.strip) {
      if (drive) { rect(drive.x, y.D + SIDEWALK, drive.w, y.strip, fill("concrete"), ' stroke="#9A9A94"'); }
      under += '<rect x="' + X + '" y="' + ft(H + walkway + y.strip * S) + '" width="760" height="10" fill="#BDBDB6" stroke="#8B8B85"/>';
    }
    // Windows sit over the beds and the lawn, clear of the garage and the porch.
    var windows = y.beds.filter(function (b) { return !b.strip; }).concat(y.lawn ? [y.lawn] : []).filter(function (b) { return b.w * S > 130; }).map(function (b) { return X + (b.x + b.w / 2) * S; });
    under += Pics.house(X, 760, Y, drive ? [X + drive.x * S, drive.w * S] : null, path ? [clamp(X + path.x * S, X + 42 - path.w * S / 2, X + 718 - path.w * S / 2), path.w * S] : null, windows);

    // Seed goes where the picture shows its flowers: small, and with its number, but not a spot to dig.
    var sown = [];
    if (shown) { plants.forEach(function (pl, i) { if (pl.container === "seed") { shown.spots[i].forEach(function (o) {
      var best = null, low = 4;                       // the nearest gap between the plants
      y.beds.forEach(function (b) { if (!!b.strip !== !!o.strip) { return; } for (var x = b.x + 0.75; x <= b.x + b.w - 0.75; x += 0.5) { for (var v = b.y + 0.75; v <= b.y + b.h - 0.75; v += 0.5) {
        var at = { x: x, y: v }, d = dist(at, o);
        if (d < low && y.spots.every(function (s) { return off(at, s) >= s.w / 2 + 0.5; }) && placed.every(function (q) { return dist(at, q) >= (q.tree ? 1.5 : q.w * 0.3 + 0.9); }) && sown.every(function (q) { return dist(at, q) >= 2; })) { low = d; best = at; }
      } } });
      if (best) { sown.push({ x: best.x, y: best.y, key: i, w: 2 }); }
    }); } }); }
    // From the back to the front, so what stands nearer the street covers what is behind it.
    var things = placed.map(function (q) { return { y: q.y, q: size ? Object.assign({}, q, { w: size(q) }) : q }; }).concat((size && size.day ? [] : sown).map(function (o) { return { y: o.y, sown: o }; }), y.spots.map(function (o) { return { y: o.y, spot: o }; }), more.boulders.map(function (o) { return { y: o.y, rock: o }; }), more.lights.map(function (o) { return { y: o.y, light: o }; }))
      .sort(function (a, b) { return a.y - b.y; });
    things.forEach(function (o, n) {
      var q = o.q || o.spot || o.rock || o.light || o.sown, cx = X + q.x * S, tree = !!(o.q && q.tree), k = (tree ? Math.min(q.w, TREE_FT) : q.w || 0) * S / 100, foot = Y + q.y * S, up;
      if (o.light) { over += '<g transform="translate(' + ft(cx) + " " + ft(foot) + ') scale(0.34)">' + Pics.light() + "</g>"; return; }
      if (tree && q.w > TREE_FT) { rings += '<circle cx="' + ft(cx) + '" cy="' + ft(foot) + '" r="' + ft(q.w * S / 2) + '" fill="none" stroke="#fff" stroke-width="2.5" stroke-dasharray="1 8" stroke-linecap="round" clip-path="url(#' + id + 'yard)"/>'; }
      if (!tree) { foot += q.w * S * 0.24; }           // the middle of the drawn plant sits near its spot, not its lower edge
      over += '<ellipse cx="' + ft(cx) + '" cy="' + ft(foot - 1) + '" rx="' + ft(k * (tree ? 26 : 45)) + '" ry="' + ft(k * (tree ? 7 : 11)) + '" fill="#1B130B" opacity="0.32"/>';
      if (o.sown) { over += '<g transform="translate(' + ft(cx) + " " + ft(foot) + ") scale(" + (Math.round(k * 1000) / 1000) + ')">' + drawn[q.key].markup + "</g>"; if (!sown.slice(0, sown.indexOf(q)).some(function (v) { return v.key === q.key && dist(v, q) < 4; })) { tags.push([cx, foot - k * drawn[q.key].height * 0.35, String(q.key + 1), q.w * S]); } return; }
      if (o.rock) { over += '<g transform="translate(' + ft(cx) + " " + ft(foot) + ')">' + Pics.boulder(Pics.dice("rock" + n), q.w * S) + "</g>"; return; }
      if (o.spot) {
        if (BUILT[q.kind]) {
          var bw = (q.w + 2 * (q.half || 0)) * S, at = '<g transform="translate(' + ft(cx) + " " + ft(Y + q.y * S) + ')">';
          over += at + (q.kind === "seat_wall" ? Pics.wall(bw, q.w * S) : q.kind === "fountain" ? Pics.fountain(bw) : '<ellipse rx="' + ft(bw / 2) + '" ry="' + ft(bw * 0.42) + '" fill="#D8D2C4" stroke="#8B8B85" stroke-width="1.5"/>' + (q.kind === "fire_pit" ? '<ellipse rx="' + ft(bw / 4) + '" ry="' + ft(bw * 0.2) + '" fill="#3B332C" stroke="#8B8B85" stroke-width="3"/>' : "")) + "</g>";
          return;
        }
        if (q.kind === "flat") { over += '<ellipse cx="' + ft(cx) + '" cy="' + ft(Y + q.y * S) + '" rx="' + ft(q.w * S / 2) + '" ry="' + ft(q.w * S * 0.42) + '" fill="#D8D2C4" stroke="#8B8B85" stroke-width="1.5"/>'; tags.push([cx, Y + q.y * S + 4, "stays"]); return; }
        var old = q.kind === "tree", keep = Pics.plant({ kind: old ? "tree" : "shrub", leaf: "green" }, "stays"), big = old ? 5 * S / 100 : k;
        over += '<g opacity="0.62" transform="translate(' + ft(cx) + " " + ft(foot) + ") scale(" + (Math.round(big * 1000) / 1000) + ')">' + keep.markup + "</g>"; tags.push([cx, foot - big * (old ? 64 : 34), "stays"]); return;
      }
      up = lift(plants[q.key], drawn[q.key]);
      over += '<use href="#' + id + "p" + q.key + '" transform="translate(' + ft(cx) + " " + ft(foot) + ") scale(" + (Math.round(k * (n % 2 ? -1000 : 1000)) / 1000) + " " + (Math.round(k * up * 1000) / 1000) + ')"/>';
      // A young plant is smaller than its number, which then stands above it.
      tags.push([cx, size && q.w * S < 44 ? foot - k * up * drawn[q.key].height - 13 : foot - k * up * drawn[q.key].height * (q.tree ? 0.72 : 0.42), String(q.key + 1), q.w * S]);
    });
    Pics.put(svg, "<defs>" + defs + "</defs>" + under + rings + over);

    var small = sv("g", { "class": "pm-small" }), spotted = tags.filter(function (g) { return g[2] !== "stays"; }).map(function (g) { return [g[0], g[1], g[2]]; }); svg.appendChild(small);
    function add(tag, at, text) { small.appendChild(sv(tag, at, text)); }
    function words(x, v, text, size, turn, halo) {
      var at = { x: ft(x), y: ft(v), "text-anchor": "middle", "font-size": size, "font-weight": 700, fill: "#15231B" };
      if (halo) { at.stroke = "#fff"; at["stroke-width"] = 4; at["paint-order"] = "stroke"; at["stroke-linejoin"] = "round"; }
      if (turn) { at.transform = "rotate(-90 " + ft(x) + " " + ft(v) + ")"; }
      add("text", at, text);
    }
    // Numbers that would cover each other move down a little.
    function badge(g) { return g[2] === "stays" ? 12 : clamp(g[3] * 0.24, 6.5, 12); }
    tags.sort(function (a, b) { return a[1] - b[1]; }).forEach(function (g, i) {
      var before = tags.slice(0, i), clear = function (x, v) { return before.every(function (o) { return Math.sqrt((o[0] - x) * (o[0] - x) + (o[1] - v) * (o[1] - v)) >= badge(o) + badge(g); }); }, step = 6;
      for (var turn = 0; turn < 40 && !clear(g[0], g[1]); turn += 1) {
        var tries = [[0, 1], [1, 0], [-1, 0], [0, -1], [0.7, 0.7], [-0.7, 0.7], [0.7, -0.7], [-0.7, -0.7]].map(function (d) { var far = step * (1 + Math.floor(turn / 2)); return [g[0] + d[0] * far, g[1] + d[1] * far]; });
        var hit = tries.filter(function (t2) { return clear(t2[0], t2[1]) && t2[0] > X && t2[0] < X + 760 && (g[1] > H ? t2[1] > H : t2[1] < H - 4); })[0];
        if (hit) { g[0] = hit[0]; g[1] = hit[1]; }
      }
    });
    tags.forEach(function (g) {
      if (g[2] === "stays") { words(g[0], g[1], "stays", 13, false, true); return; }
      var r = clamp(g[3] * 0.24, 6.5, 12);
      add("circle", { cx: ft(g[0]), cy: ft(g[1]), r: ft(r), fill: "#fff", stroke: "#15231B", "stroke-width": 1.4 });
      words(g[0], g[1] + r * 0.4, g[2], ft(r * 1.15));
    });
    words(X + 380, 60, "HOUSE", 17, false, true);
    if (drive) { words(X + (drive.x + drive.w / 2) * S, Y - 24, "GARAGE", 14, false, true); words(X + (drive.x + drive.w / 2) * S, Y + y.D * S * 0.6, "DRIVEWAY", 15); }
    if (y.lawn) { words(X + (y.lawn.x + y.lawn.w / 2) * S, Y + y.D * S / 2, "LAWN STAYS", 14, y.lawn.w * S < 110, true); }
    words(X + 380, H + (y.strip ? walkway / 2 + 5 : 22), "SIDEWALK", 14);
    if (y.strip) { words(38, H + walkway + y.strip * S / 2 + 4, ft(y.strip) + " ft", 13); }
    // How deep on the left, how wide below, each part and the whole, then a scale bar.
    function span(a, b, v, text) { add("path", { d: "M" + ft(a) + " " + ft(v) + "H" + ft(b) + "M" + ft(a) + " " + ft(v - 5) + "v10M" + ft(b) + " " + ft(v - 5) + "v10", stroke: "#15231B", "stroke-width": 1.4, fill: "none" }); words((a + b) / 2, v - 7, text, 13, false, true); }
    y.beds.filter(function (b) { return !b.strip; }).concat(y.paving, y.lawn ? [y.lawn] : []).forEach(function (v) { span(X + v.x * S, X + (v.x + v.w) * S, B + 60, ft(v.w) + (v.w * S > 46 ? " ft" : "")); });
    span(X, X + 760, B + 88, "Yard width " + ft(y.W) + " ft");
    add("path", { d: "M50 " + Y + "V" + ft(H) + "M45 " + Y + "h10M45 " + ft(H) + "h10", stroke: "#15231B", "stroke-width": 1.4, fill: "none" });
    words(38, Y + y.D * S / 2, "House to sidewalk " + ft(y.D) + " ft", 13, true);
    add("path", { d: "M" + X + " " + ft(B + 112) + "h" + ft(10 * S) + [0, 5, 10].map(function (f) { return "M" + ft(X + f * S) + " " + ft(B + 107) + "v10"; }).join(""), stroke: "#15231B", "stroke-width": 2, fill: "none" });
    ["0", "5", "10 ft"].forEach(function (n, i) { words(X + i * 5 * S, B + 130, n, 12); });
    bigWords(svg, y, spotted, X, Y);
    return { svg: svg, bed: bed, walk: walk, path: !!path, drive: !!drive, tags: spotted };
  }

  // A close look at a plant or a material for the legend.
  function swatch(markup, box) { var n = sv("svg", { viewBox: box, "aria-hidden": "true" }); return window.YardVizPics.put(n, markup); }
  // Legend pictures are photos where we have one (ADR-0068): Grant found the drawings too far from the real plant.
  function featurePic(kind, markup, box) { return window.YardVizPhotos.ground(kind, function () { return swatch(markup, box); }); }
  function groundSwatch(kind) { return window.YardVizPhotos.ground(kind, function () { return groundDrawing(kind); }); }
  function groundDrawing(kind) {
    var P = window.YardVizPics, id = "pms" + (serial += 1);
    return swatch(kind === "stone" || kind === "paver" ? P.paving(kind, 0, 0, 90, 44) : kind === "stepping" ? "<defs>" + P.ground("mulch", id) + '</defs><rect width="90" height="44" fill="url(#' + id + ')"/><g transform="translate(90 0) rotate(90)">' + P.stepping(4, 0, 36, 90) + "</g>"
      : "<defs>" + P.ground(kind, id) + '</defs><rect width="90" height="44" fill="url(#' + id + ')"/>', "0 0 90 44");
  }

  function draw(y, plants, placed, color) {
    var S = Math.min(24, 780 / y.W), X = 14, Y = 44, H = Y + y.D * S, w = X + y.W * S + 62, B = H + (y.strip ? (SIDEWALK + y.strip) * S - 2 : 0), h = B + 124;
    var svg = sv("svg", { viewBox: "0 0 " + ft(w) + " " + ft(h), role: "img", "aria-label": "Planting map to scale, seen from above with the house at the top" }); svg.at = { x: X, s: S };
    function add(tag, at, text) { svg.appendChild(sv(tag, at, text)); }
    function rect(x, yy, ww, hh, fill, stroke) { add("rect", { x: X + x * S, y: Y + yy * S, width: ww * S, height: hh * S, fill: fill, stroke: stroke || "none" }); }
    function words(x, yy, text, size, bold, turn) {
      var at = { x: x, y: yy, "text-anchor": "middle", "font-size": size || 13, fill: "#15231B", "class": "pm-small" };
      if (bold) { at["font-weight"] = 700; }
      if (turn) { at.transform = "rotate(-90 " + x + " " + yy + ")"; }
      add("text", at, text);
    }
    add("rect", { x: X, y: 6, width: y.W * S, height: 38, fill: "#E9E4DA" }); words(X + y.W * S / 2, 30, "HOUSE", 14, true);
    y.beds.forEach(function (b) { rect(b.x, b.y, b.w, b.h, "#F1E7D8", "#8A6F4D"); });
    if (y.lawn) { rect(y.lawn.x, 0, y.lawn.w, y.D, "#D5E8CC"); words(X + (y.lawn.x + y.lawn.w / 2) * S, Y + y.D * S / 2, "Lawn stays", 13, false, y.lawn.w * S < 80); }
    y.paving.forEach(function (p) { rect(p.x, 0, p.w, y.D, "#DEDEDA"); words(X + (p.x + p.w / 2) * S, Y + y.D * S / 2, p.name, 13, false, p.w * S < 80); });
    rect(0, y.D, y.W, y.strip ? SIDEWALK : 26 / S, "#DEDEDA"); words(X + y.W * S / 2, H + (y.strip ? SIDEWALK * S / 2 + 4 : 18), "Sidewalk");
    if (y.strip) { y.paving.forEach(function (p) { if (p.name === "Driveway") { rect(p.x, y.D + SIDEWALK, p.w, y.strip, "#DEDEDA"); } }); }
    y.spots.forEach(function (s) {
      if (BUILT[s.kind]) {
        var long = (s.w + 2 * (s.half || 0)) * S; add("rect", { x: X + s.x * S - long / 2, y: Y + (s.y - s.w / 2) * S, width: long, height: s.w * S, rx: s.half ? 2 : s.w * S / 2, fill: "#CFC7B6", stroke: "#6E5B45", "stroke-width": 1.5 });
        words(X + s.x * S, Y + (s.half ? s.y - s.w / 2 : s.y) * S + (s.half ? -4 : 4), BUILT[s.kind].name.replace("Stone s", "S"), 11); return;
      }
      add("circle", { cx: X + s.x * S, cy: Y + s.y * S, r: s.w * S / 2, fill: "#fff", stroke: "#4D7A52", "stroke-width": 2, "stroke-dasharray": "5 4" });
      if (s.w * S >= 34) { words(X + s.x * S, Y + s.y * S + 4, "stays", 11); }
    });
    placed.slice().sort(function (a, b) { return a.tree - b.tree; }).forEach(function (q) {
      var cx = X + q.x * S, cy = Y + q.y * S, r = q.w * S / 2;
      if (q.tree) {
        add("circle", { cx: cx, cy: cy, r: r, fill: "none", stroke: "#1B6B43", "stroke-width": 2, "stroke-dasharray": "2 5", "stroke-linecap": "round" });
        add("circle", { cx: cx, cy: cy, r: 11, fill: "#1B6B43" });
        add("text", { x: cx, y: cy + 4.5, "text-anchor": "middle", "font-size": 13, "font-weight": 700, fill: "#fff", "class": "pm-small" }, String(q.key + 1));
        return;
      }
      add("circle", { cx: cx, cy: cy, r: Math.max(2, r - 0.7), fill: color[q.key], "fill-opacity": 0.85, stroke: "#3D4F43", "stroke-width": 1 });
      if (q.w * S >= 13) { words(cx, cy + Math.min(13, q.w * S * 0.6) * 0.36, String(q.key + 1), Math.min(13, q.w * S * 0.6), true); }
      else { add("circle", { cx: cx, cy: cy, r: 1, fill: "#15231B" }); }
    });
    // Measurements along the sidewalk and down the side, then a scale bar.
    var parts = y.beds.filter(function (b) { return !b.strip; }).concat(y.paving, y.lawn ? [y.lawn] : []).sort(function (a, b) { return a.x - b.x; }), dy = B + 54;
    parts.forEach(function (p) {
      var a = X + p.x * S, b = X + (p.x + p.w) * S;
      add("path", { d: "M" + ft(a) + " " + dy + "H" + ft(b) + "M" + ft(a) + " " + (dy - 5) + "v10M" + ft(b) + " " + (dy - 5) + "v10", stroke: "#15231B", fill: "none" });
      words((a + b) / 2, dy - 8, ft(p.w) + (p.w * S > 44 ? " ft" : ""), 12, true);
    });
    var sx = X + y.W * S + 14;
    add("path", { d: "M" + ft(sx) + " " + Y + "V" + ft(H) + "M" + ft(sx - 5) + " " + Y + "h10M" + ft(sx - 5) + " " + ft(H) + "h10", stroke: "#15231B", fill: "none" });
    words(sx + 24, Y + y.D * S / 2 + 4, ft(y.D) + " ft", 12, true);
    if (y.strip) { words(sx + 24, H + (SIDEWALK + y.strip / 2) * S + 4, ft(y.strip) + " ft", 12, true); }
    add("path", { d: "M" + X + " " + (dy + 34) + "h" + ft(10 * S) + "M" + X + " " + (dy + 29) + "v10M" + ft(X + 5 * S) + " " + (dy + 29) + "v10M" + ft(X + 10 * S) + " " + (dy + 29) + "v10", stroke: "#15231B", "stroke-width": 2, fill: "none" });
    ["0", "5", "10 ft"].forEach(function (t, i) { words(X + i * 5 * S + (i === 2 ? 6 : i === 0 ? 4 : 0), dy + 54, t, 12); });
    svg.tags = placed.map(function (q) { return [X + q.x * S, Y + q.y * S, String(q.key + 1)]; }); bigWords(svg, y, svg.tags, X, Y);
    return svg;
  }

  // Where a map wider than the screen opens: the stretch with the most plants, centered on them. xs: the plants' places, seen: the width in view.
  function start(xs, seen, whole) {
    var best = [];
    xs.forEach(function (from) { var inside = xs.filter(function (x) { return x >= from && x <= from + seen * 0.88; }); if (inside.length > best.length) { best = inside; } });
    if (!best.length) { return 0; }
    return Math.max(0, Math.min(whole - seen, (Math.min.apply(null, best) + Math.max.apply(null, best) - seen) / 2));
  }
  // On a phone the map opens with the whole yard in view and fewer, bigger numbers. A tap, or "Close-up", shows it large and sideways to swipe.
  function views(scroll, svg, tags) {
    var bar = el("div", null, "pm-views"), hint = el("p", null, "pg-progress pm-swipe"), wide = svg.viewBox.baseVal.width, narrow = false, close = false;
    var buttons = ["Whole yard", "Close-up"].map(function (name, i) { var b = el("button", name, "sh-btn"); b.type = "button"; b.addEventListener("click", function () { look(i === 1); }); bar.appendChild(b); return b; });
    bar.setAttribute("role", "group"); bar.setAttribute("aria-label", "Map size"); bar.hidden = hint.hidden = true;
    scroll.parentNode.insertBefore(bar, scroll); scroll.parentNode.insertBefore(hint, scroll);
    // at: the spot that was tapped, which stays under the finger. Without one the close-up starts where most plants are.
    function look(big, at) {
      var r = svg.getBoundingClientRect(), fx = at && (at.clientX - r.left) / r.width, fy = at && (at.clientY - r.top) / r.height;
      close = big; scroll.classList.toggle("pm-whole", narrow && !big); scroll.classList.toggle("pm-close", narrow && big);
      buttons.forEach(function (b, i) { b.setAttribute("aria-pressed", String((i === 1) === big)); });
      bar.hidden = hint.hidden = !narrow;
      hint.textContent = big ? "Swipe sideways to look around. Tap the map to see the whole yard." : "Tap a spot on the map to look closer. The close-up has every number and distance.";
      if (!narrow || !big) { scroll.scrollLeft = 0; } else {
        var k = svg.getBoundingClientRect().width / wide, seen = scroll.clientWidth, whole = scroll.scrollWidth;
        scroll.scrollLeft = at ? fx * whole - seen / 2 : start(tags.map(function (g) { return g[0] * k; }), seen, whole);
      }
      if (at) { r = svg.getBoundingClientRect(); window.scrollBy(0, r.top + fy * r.height - at.clientY); }
    }
    svg.addEventListener("click", function (e) { if (narrow) { look(!close, e); } });
    if (!window.ResizeObserver) { return; }
    new ResizeObserver(function () {      // the dig plan has no size until it is opened
      var small = scroll.clientWidth < NARROW;
      if (scroll.clientWidth && small !== narrow) { narrow = small; look(close); }
    }).observe(scroll);
  }
  var NARROW = 620, BIG = 19;             // px: a map narrower than this gets the two views; BIG is a number's radius in the whole-yard view, in map units
  // Which numbers the whole-yard view shows: every kind of plant once, then its other groups where there is room. tags: [x, y, number].
  // word: the middle of a word that has to stay readable.
  function fewer(tags, right, bottom, word) {
    var out = [], seen = {};
    function clear(x, y) { return x > BIG && y > BIG && x < right - BIG && y < bottom - BIG && !(word && Math.abs(x - word[0]) < 72 + BIG && Math.abs(y - word[1]) < 12 + BIG) && out.every(function (o) { return Math.sqrt((o[0] - x) * (o[0] - x) + (o[1] - y) * (o[1] - y)) >= 2 * BIG + 2; }); }
    tags.forEach(function (g) {
      if (seen[g[2]]) { return; }
      var same = tags.filter(function (o) { return o[2] === g[2]; }), hit = same.filter(function (o) { return clear(o[0], o[1]); })[0];
      for (var far = 8; !hit && far <= 96; far += 8) { for (var a = 0; a < 8 && !hit; a += 1) { var x = g[0] + far * Math.cos(a * Math.PI / 4), y = g[1] + far * Math.sin(a * Math.PI / 4); if (clear(x, y)) { hit = [x, y]; } } }
      if (hit) { seen[g[2]] = 1; out.push([hit[0], hit[1], g[2]]); }
    });
    tags.forEach(function (g) { if (clear(g[0], g[1]) && out.every(function (o) { return o[2] !== g[2] || Math.sqrt((o[0] - g[0]) * (o[0] - g[0]) + (o[1] - g[1]) * (o[1] - g[1])) > 130; })) { out.push(g); } });
    return out;
  }
  // The words and numbers of the whole-yard view, large enough to read when the map is as narrow as a phone. The stylesheet shows them only there.
  function bigWords(svg, y, tags, X, Y) {
    var S = svg.at.s, H = Y + y.D * S, box = svg.viewBox.baseVal, g = sv("g", { "class": "pm-big" }), mid = X + y.W * S / 2, drive = y.paving.filter(function (v) { return v.name === "Driveway"; })[0];
    function words(x, v, text, turn, size) {
      var at = { x: ft(x), y: ft(v), "text-anchor": "middle", "font-size": size || 25, "font-weight": 800, fill: "#15231B", stroke: "#fff", "stroke-width": 6, "paint-order": "stroke", "stroke-linejoin": "round" };
      if (turn) { at.transform = "rotate(-90 " + ft(x) + " " + ft(v) + ")"; }
      g.appendChild(sv("text", at, text));
    }
    words(mid, Y > 100 ? 62 : 34, "HOUSE");
    if (drive) { words(X + (drive.x + drive.w / 2) * S, Y + y.D * S / 2, "DRIVEWAY", drive.w * S < 170); }
    if (y.lawn) { words(X + (y.lawn.x + y.lawn.w / 2) * S + 8, Y + y.D * S / 2, "LAWN", y.lawn.w * S < 100); }
    var side = H + (y.strip ? SIDEWALK * S / 2 + 8 : 26); words(mid, side, "SIDEWALK");
    words(mid, box.height - 34, "Yard: " + ft(y.W) + " ft wide, " + ft(y.D) + " ft deep", false, 28);
    fewer(tags, box.width, box.height - 70, [mid, side - 9]).forEach(function (t) {
      g.appendChild(sv("circle", { cx: ft(t[0]), cy: ft(t[1]), r: BIG, fill: "#fff", stroke: "#15231B", "stroke-width": 2.5 }));
      g.appendChild(sv("text", { x: ft(t[0]), y: ft(t[1] + 9), "text-anchor": "middle", "font-size": 26, "font-weight": 800, fill: "#15231B" }, t[2]));
    });
    svg.appendChild(g);
  }

  // How wide a plant is some years after planting (ADR-0072). A rough guide: perennials, grasses and groundcovers are about full size by year 3, shrubs and
  // trees take longer. Nothing starts wider than its pot allows or ends wider than its full-grown width.
  var TIMES = [["day", "Planting day"], ["1", "Year 1"], ["3", "Year 3"], ["full", "Full grown"]];
  var POTS = { "4-inch": 0.4, flat: 0.4, "1 gallon": 0.8, "5 gallon": 1.3, "15 gallon": 2.5, "24-inch box": 3.5 }, SLOW = { shrub: [0.35, 0.7], tree: [0.2, 0.4], succulent: [0.4, 0.75] };
  function grown(pl, when) {
    var full = Number(pl.mature_width_ft) || 2, start = Math.min(full, POTS[pl.container] || 0.8), pace = SLOW[pl.look && pl.look.kind] || [0.5, 1];
    return when === "day" ? start : when === "1" ? Math.max(start, full * pace[0]) : when === "3" ? Math.max(start, full * pace[1]) : full;
  }
  // The picture with a button for each time. It opens, and prints, full grown.
  function years(holder, make) {
    var bar = el("div", null, "pm-years"), note = el("p", null, "pg-progress pm-swipe"), body = el("div"), now = "full";
    bar.setAttribute("role", "group"); bar.setAttribute("aria-label", "How grown the plants are");
    var buttons = TIMES.map(function (t) { var b = el("button", t[1], "sh-btn"); b.type = "button"; b.addEventListener("click", function () { look(t[0]); }); bar.appendChild(b); return b; });
    function look(when) {
      now = when; body.textContent = "";
      buttons.forEach(function (b, i) { b.setAttribute("aria-pressed", String(TIMES[i][0] === when)); });
      note.textContent = when === "full" ? "Tap a time to see how small the plants start." : when === "day" ? "Plants in their pots' size. The gaps are normal: they leave room to grow." : "A rough guide to plant size, not a promise. Water, soil, sun and pruning change the pace.";
      var scroll = el("div", null, "pm-scroll"), pic = make(when); scroll.appendChild(pic.svg); body.appendChild(scroll); views(scroll, pic.svg, pic.tags);
    }
    holder.appendChild(bar); holder.appendChild(note); holder.appendChild(body); look("full");
    if (window.addEventListener) { window.addEventListener("beforeprint", function () { if (now !== "full") { look("full"); } }); }
  }

  function panel(title) { var b = el("section", null, "pm-panel"); b.appendChild(el("h3", title)); return b; }
  // The map with its legends, then the dig plan: the same spots as plain circles with their distances.
  function layout(m, p) {
    var plants = p.shopping.plants, y = yard(m), shown = fromPicture(y, plants, p.seen), built = ((shown || {}).built || []).filter(function (o) { return has(p, BUILT[o.kind].feature); });
    y.spots = y.spots.concat(built);
    return { y: y, shown: shown, built: built, out: place(y, plants, shown) };
  }
  // Plants that don't all fit, as "place on the list-how many fit", for the shopping list. Empty when all of them do.
  function fit(p) {
    var m = saved(p.id), list = (p.shopping || {}).plants || [];
    if (!m || missing(p)) { return ""; }
    var short = layout(m, p).out.short;
    return Object.keys(short).filter(function (k) { return short[k] > 0; }).map(function (k) { return k + "-" + (list[k].quantity - short[k]); }).join(".");
  }
  function show(box, m, p) {
    var plants = p.shopping.plants, all = layout(m, p), y = all.y, shown = all.shown, built = all.built, out = all.out, color = colors(plants), count = {}, sheet = el("div", null, "pm-sheet"), holder = el("div", null, "pm-time"), side = el("div", null, "pm-side");
    var list = el("ul", null, "pm-legend"), a = panel("Plants"), b = panel("Ground and features"), kinds = el("ul", null, "pm-legend"), dig = el("details", null, "pg-more pm-dig"), table = el("table", null, "pl-table"), body = el("tbody");
    var more = extras(y, out.placed, p, shown), pic = picture(y, plants, out.placed, p, more, shown);
    out.placed.forEach(function (q) { count[q.key] = (count[q.key] || 0) + 1; });
    plants.forEach(function (pl, i) {
      var li = el("li"), txt = el("div"), n = count[i] || 0, tree = pl.look && pl.look.kind === "tree", d = art(pl, i), look = mapped(pl) || pl.container === "seed";
      li.appendChild(el("span", String(i + 1), "pm-key"));
      li.appendChild(window.YardVizPhotos.plant(pl.look, function () { return swatch(look ? '<rect x="-60" y="-120" width="120" height="140" fill="#E4EEDC"/>' + d.markup : '<rect x="-60" y="-120" width="120" height="140" fill="#E4EEDC"/>', "-42 " + (-d.height * (tree ? 0.98 : 0.94)) + " 84 " + (d.height > 60 ? 50 : 38)); }));
      li.appendChild(txt);
      txt.appendChild(el("strong", pl.name + (mapped(pl) ? "\u00a0×\u00a0" + n : "")));
      txt.appendChild(el("span", !mapped(pl) ? (pl.container === "seed" ? (shown && shown.spots[i].length ? "Seed: scatter it around these spots" : "Seed: scatter it in the gaps") : "Not on the map. Plant it " + (pl.where || "where the plan says") + ".")
        : tree ? "Tree, " + ft(pl.mature_width_ft) + " ft wide full grown" + (pl.mature_width_ft > TREE_FT ? " (dotted ring)" : "") : ft(pl.spacing_ft || pl.mature_width_ft) + " ft apart"));
      if (out.short[i] > 0) { txt.appendChild(el("span", !n ? "No room for it at its full size, so leave it out." : "Room for " + n + " of the " + pl.quantity + " on your list, so buy " + n + ".", "pl-warn")); }
      else if (pl.by_size > pl.quantity) { txt.appendChild(el("span", pl.quantity + " fit your yard, so buy " + pl.quantity + ", not " + pl.by_size + ".")); }
      if (n && shown && shown.found > 1 && !shown.spots[i].length) { txt.appendChild(el("span", "We couldn't tell where it is in the picture, so it stands where there is room.")); }
      list.appendChild(li);
    });
    a.appendChild(list);
    function row(node, name, note) { var li = el("li"), txt = el("div"); li.appendChild(node); txt.appendChild(el("strong", name)); if (note) { txt.appendChild(el("span", note)); } li.appendChild(txt); kinds.appendChild(li); }
    row(groundSwatch(pic.bed), GROUND_NAMES[pic.bed], "In the beds");
    if (pic.path && !(pic.drive && pic.walk === "concrete")) { row(groundSwatch(pic.walk), GROUND_NAMES[pic.walk], "Walk"); }
    // The shopping list can have a second ground. The map doesn't know where it goes, so it says so.
    [["granite", /decomposed granite/], ["gravel", /gravel|pebble|river rock/]].forEach(function (g) {
      var listed = ((p.shopping || {}).materials || []).some(function (m) { return g[1].test(String(m.item).toLowerCase()); });
      if (listed && pic.bed !== g[0] && pic.walk !== g[0] && !(g[0] === "gravel" && pic.bed === "dark")) { row(groundSwatch(g[0]), GROUND_NAMES[g[0]], "On your shopping list, but not drawn"); }
    });
    if (pic.drive) { row(groundSwatch("concrete"), "Concrete", pic.path && pic.walk === "concrete" ? "Walk, driveway and sidewalk" : "Driveway and sidewalk"); }
    if (y.lawn) { row(groundSwatch("lawn"), "Lawn", "Stays"); }
    if (more.boulders.length) { row(featurePic("boulder", '<g transform="translate(45 38)">' + window.YardVizPics.boulder(window.YardVizPics.dice("rock"), 60) + "</g>", "0 0 90 44"), "Boulder × " + more.boulders.length, shown && shown.rocks.length ? "Close to where the picture has them" + (/boulder/.test(says(p)) ? "" : ", but not on your shopping list") : "Suggested spots, where there is room"); }
    if (more.lights.length) { row(featurePic("light", '<g transform="translate(45 42) scale(0.4)">' + window.YardVizPics.light() + "</g>", "0 0 90 44"), "Path light × " + more.lights.length, "Suggested spots, beside the walk"); }
    Object.keys(BUILT).forEach(function (k) {
      if (!has(p, BUILT[k].feature)) { return; }
      var n = built.filter(function (o) { return o.kind === k; }).length, P = window.YardVizPics;
      row(featurePic(k, '<g transform="translate(45 26)">' + (k === "seat_wall" ? P.wall(70, 14) : k === "fountain" ? P.fountain(40) : '<ellipse rx="34" ry="14" fill="#D8D2C4" stroke="#8B8B85" stroke-width="1.5"/>') + "</g>", "0 0 90 44"), BUILT[k].name + (n > 1 ? " × " + n : ""), n ? "Close to where the picture has it" : "In your plan, but we couldn't tell where it is in the picture. Leave room for it before you plant.");
    });
    b.appendChild(kinds); side.appendChild(a); side.appendChild(b); var left = el("div"), notes = panel("Good to know"), checks = el("ul", null, "pm-checks"), lab = (p.prefs && p.prefs.labels) || {};
    [out.placed.length + " plants for about " + Number(p.shopping.bed_sqft || y.sqft).toLocaleString("en-US") + " sq ft of beds." + (Object.keys(out.short).some(function (k) { return out.short[k] > 0; }) ? "" : " The numbers match your shopping list."), "Plants are spaced for their full-grown size. Gaps between young plants are normal for the first years.",
      "Set the pots out and look from the street before you dig."].forEach(function (t2) { checks.appendChild(el("li", t2)); });
    notes.appendChild(checks);
    left.appendChild(el("p", (lab.area || "Front yard") + " planting map" + (lab.style ? " (" + lab.style + ")" : ""), "pm-title"));
    left.appendChild(holder); left.appendChild(notes); years(holder, function (when) {
      if (when === "full") { return pic; }
      var size = function (q) { return grown(plants[q.key], when); }; size.day = when === "day";      // seed shows nothing yet on planting day
      return picture(y, plants, out.placed, p, more, shown, size);
    }); sheet.appendChild(left); sheet.appendChild(side); box.appendChild(sheet);
    dig.appendChild(el("summary", "Dig plan: exact spot for every plant")); table.appendChild(body);
    var circles = el("div", null, "pm-scroll"); var plain = draw(y, plants, out.placed, color); circles.appendChild(plain); dig.appendChild(circles); views(circles, plain, plain.tags);
    var head = el("tr"), th = el("thead");
    ["Plant", "From the left edge", "From the house"].forEach(function (t) { head.appendChild(el("th", t)); });
    th.appendChild(head); table.insertBefore(th, body);
    out.placed.slice().sort(function (a, b) { return (a.key - b.key) || (a.x - b.x) || (a.y - b.y); }).forEach(function (q) {
      var tr = el("tr"); [(q.key + 1) + ". " + plants[q.key].name, ft(q.x) + " ft", q.y > y.D ? ft(q.y - y.D - SIDEWALK) + " ft past the sidewalk" : ft(q.y) + " ft"].forEach(function (t) { tr.appendChild(el("td", t)); }); body.appendChild(tr);
    });
    dig.appendChild(table); box.appendChild(dig);
    box.appendChild(el("p", "The ground is drawn to scale from your measurements. Full grown shows plants at their full width, except large trees, and the house is only a stand-in. Left and right are as you see them from the sidewalk. In the dig plan, each spot is a plant's center. " +
      "It is a suggested layout for a straight yard, not a survey or a construction plan. Where beds are full, plants sit a little closer or lean over an edge. " + (shown && shown.found ? "Plants stand as close to their place in the design picture as their full-grown size allows, and there can be more of them here, because the list fills the beds. " : "The groups can sit differently than in the picture. ") +
      "Set the pots out and adjust before you dig, and call 811 first." + (y.strip ? " By the street, trim plants back from the sidewalk and the curb, and ask your city first: it can have its own rules for that strip." : ""), "pl-fine"));
  }

  // ---------- the measurements ----------
  function key(id) { return "yv_yard_" + id; }
  function saved(id) {
    try { var m = JSON.parse(localStorage.getItem(key(id))); return m && m.drive && m.walk && m.lawn && !problem(m) ? m : null; } catch (e) { return null; }
  }
  // The measurements stay with the design on the account too, so the phone in the yard has the same map (ADR-0072). `at` tells which copy is newer.
  function store(id, m) { try { localStorage.setItem(key(id), JSON.stringify(m)); return true; } catch (e) { return false; } }
  function send(id, m) {
    var stop = window.AbortController ? new AbortController() : null; if (stop) { setTimeout(function () { stop.abort(); }, 6000); }
    return fetch("/api/designs/" + id + "/yard", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(m), signal: stop ? stop.signal : undefined })
      .then(function (r) { return r.ok; }).catch(function () { return false; });
  }
  // True when the account's copy is newer than this browser's, which then follows it.
  function adopt(id, theirs) {
    var mine = saved(id);
    if (theirs && theirs.drive && theirs.walk && theirs.lawn && !problem(theirs) && (!mine || (Number(theirs.at) || 0) > (Number(mine.at) || 0))) { return store(id, theirs); }
    if (mine && (!theirs || (Number(mine.at) || 0) > (Number(theirs.at) || 0))) { send(id, mine); }
    return false;
  }
  // The plan with the quantities that fit the measured beds: used by the plan and by the planting guide, so both have one number. fail(status, body): why there is none.
  function load(id, fail) {
    function ask(more) {
      var size = beds(id), query = (size ? "?beds=" + size : "") + (size && more ? "&fit=" + more : "");
      return fetch("/api/designs/" + id + "/plan" + query, { credentials: "same-origin" });
    }
    function read(r) { return r.json().catch(function () { return {}; }).then(function (body) { if (!r.ok) { fail(r.status, body); throw new Error("plan"); } return body; }); }
    return ask().then(read).then(function (p) { return adopt(id, p.yard) ? ask().then(read) : p; }).then(function (p) {
      // The map knows how many full-grown plants fit the real shape of the beds. When it's fewer, the list, its totals and the rebate worksheet are asked for once
      // more with those numbers, so the page has one number to buy. If that fails, the map's legend still says it.
      var room = beds(id) ? fit(p) : "";
      if (!room) { return p; }
      return ask(room).then(function (r) { return r.ok ? r.json() : null; }).then(function (q) { if (!q || !q.shopping) { return p; } q.seen = p.seen; return q; }).catch(function () { return p; });
    });
  }
  var STAYS = ["shrub", "tree", "flat"];
  // A small drawing beside each question: the yard from above, with the line to measure in orange. It follows the driveway's side and the walk.
  function sketch(name, side, walk) {
    var L = 8, R = 112, T = 18, B = 58, HOT = "#C2410C", dl = side === "right" ? 84 : L, dw = 28, wx = side === "left" ? 72 : side === "right" ? 40 : 56, ww = 10, lawn = side === "left" ? [86, R] : [L, 34], out = "";
    function box(x, y, w, h, fill, hot) { out += '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" fill="' + fill + '"' + (hot ? ' stroke="' + HOT + '" stroke-width="2.5"' : "") + "/>"; }
    function line(x1, y1, x2, y2, one) {
      var up = x1 === x2, tip = function (x, y, s) { return up ? "M" + (x - 3.5) + " " + (y + 4.5 * s) + "L" + x + " " + y + "L" + (x + 3.5) + " " + (y + 4.5 * s) : "M" + (x + 4.5 * s) + " " + (y - 3.5) + "L" + x + " " + y + "L" + (x + 4.5 * s) + " " + (y + 3.5); };
      var d = "M" + x1 + " " + y1 + "L" + x2 + " " + y2 + (one === 2 ? "" : tip(x1, y1, 1)) + (one === 1 ? "" : tip(x2, y2, -1));
      out += '<path d="' + d + '" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/><path d="' + d + '" fill="none" stroke="' + HOT + '" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>';
    }
    box(0, 0, 120, 88, "#F6F4EE"); box(L, 3, R - L, T - 3, "#B9AD9A"); box(L, T, R - L, B - T, "#D9E5CF"); box(0, B, 120, 7, "#CFCFCA"); box(0, 65, 120, 13, "#D9E5CF", name === "strip"); box(0, 78, 120, 10, "#8E8E8A");
    if (name === "lawn") { box(lawn[0], T, lawn[1] - lawn[0], B - T, "#8CC476", true); }
    if (side !== "none") { box(dl, T, dw, B - T, "#CFCFCA", name === "side"); box(dl, 65, dw, 13, "#CFCFCA"); }
    if (walk || name === "walk") { box(wx, T, ww, B - T, "#E9D9BD", name === "walk"); }
    if (name === "width") { line(L, 51, R, 51); }
    if (name === "depth") { line(60, T, 60, B); }
    if (name === "dw") { line(dl, 38, dl + dw, 38); }
    if (name === "wl") { line(L, 44, wx, 44); }
    if (name === "ww") { out += '<path d="M' + wx + " " + T + "V" + B + "M" + (wx + ww) + " " + T + "V" + B + '" stroke="' + HOT + '" stroke-width="2.6"/>'; line(wx - 13, 38, wx - 1, 38, 2); line(wx + ww + 1, 38, wx + ww + 13, 38, 1); }
    if (name === "lawn") { line(lawn[0], 38, lawn[1], 38); }
    if (name === "strip") { line(60, 65, 60, 78); }
    if (name === "spot") { out += '<circle cx="66" cy="42" r="9" fill="#5B8C4A"/>'; line(L, 42, 66, 42); line(66, T, 66, 42); }
    return out + '<text x="60" y="13.5" text-anchor="middle" font-size="9" font-weight="700" fill="#15231B">HOUSE</text><text x="60" y="86" text-anchor="middle" font-size="7.5" font-weight="700" fill="#fff">STREET</text>';
  }
  function form(m, done) {
    var f = el("form", null, "pm-form"); f.noValidate = true;      // one message for every wrong number, ours
    var err = el("p", null, "form-status error"), spots = el("div", null, "pm-spots"), grid = el("div", null, "pm-grid"), f2 = {}, aids = {};
    // The drawing goes left of the question it explains.
    function aid(name, field) { var pic = sv("svg", { viewBox: "0 0 120 88", "aria-hidden": "true" }), text = el("span", null, "pm-ask"); while (field.firstChild) { text.appendChild(field.firstChild); } field.appendChild(pic); field.appendChild(text); aids[name] = pic; return field; }
    m = m || { width: "", depth: "", drive: { side: "left", width: "" }, walk: { on: false, left: "", width: "" }, lawn: { width: 0 }, strip: { depth: 0 }, spots: [] };
    function number(name, label, value, hint) {
      var l = el("label"), i = el("input"); i.type = "number"; i.step = "0.5"; i.min = name === "width" ? "10" : name === "depth" ? "5" : "0"; i.inputMode = "decimal"; i.value = value;
      l.appendChild(el("span", label)); l.appendChild(i); if (hint) { l.appendChild(el("small", hint)); } f2[name] = i; return aid(name, l);
    }
    function choice(name, label, options, value) {
      var l = el("label"), s = el("select"); options.forEach(function (o) { var x = el("option", o[1]); x.value = o[0]; s.appendChild(x); }); s.value = value;
      l.appendChild(el("span", label)); l.appendChild(s); f2[name] = s; s.addEventListener("change", sync); return aid(name, l);
    }
    [number("width", "1. Yard width, in ft", m.width, "Along the sidewalk, with the driveway"), number("depth", "2. House to sidewalk, in ft", m.depth, "Straight out from the front wall"),
     choice("side", "3. Driveway", [["left", "On the left"], ["right", "On the right"], ["none", "None in this yard"]], m.drive.side), number("dw", "Driveway width, in ft", m.drive.width),
     choice("walk", "4. Walk from the sidewalk to the door", [["no", "None"], ["yes", "Yes, there is or will be one"]], m.walk.on ? "yes" : "no"), number("wl", "Left edge of the yard to the walk, in ft", m.walk.left, "Stand on the sidewalk, facing the house. Measure to the walk's nearest edge, and count the driveway if it's in between"), number("ww", "Walk width, in ft", m.walk.width),
     number("lawn", "5. Lawn that stays, width in ft", m.lawn.width, "0 if all of it goes"),
     number("strip", "6. Strip between sidewalk and street, depth in ft", (m.strip || { depth: 0 }).depth, "0 if there is none, or it stays as it is")].forEach(function (n) { grid.appendChild(n); });
    function sync() {
      f2.dw.closest("label").hidden = f2.side.value === "none"; f2.wl.closest("label").hidden = f2.ww.closest("label").hidden = f2.walk.value === "no"; about.hidden = !spots.children.length;
      Object.keys(aids).forEach(function (name) { aids[name].textContent = ""; window.YardVizPics.put(aids[name], sketch(name, f2.side.value, f2.walk.value === "yes")); });
    }
    var about = el("p", "Measure to the middle of it: from the left edge of the yard, and from the house.", "pm-about"); aid("spot", about);
    function spot(s) {
      var r = el("div", null, "pm-spot"), kind = el("select"), what = el("label"), inputs = [["From the left edge, ft", s.x], ["From the house, ft", s.y], ["Width, ft", s.w]].map(function (d) {
        var l = el("label"), i = el("input"); i.type = "number"; i.step = "0.5"; i.min = "0"; i.value = d[1]; l.appendChild(el("span", d[0])); l.appendChild(i); r.appendChild(l); return i;
      }), x = el("button", "Remove", "sh-btn");
      [["shrub", "Shrub"], ["tree", "Tree (width: the trunk and a foot around it)"], ["flat", "Patio or something else"]].forEach(function (o) { var c = el("option", o[1]); c.value = o[0]; kind.appendChild(c); });
      kind.value = STAYS.indexOf(s.kind) >= 0 ? s.kind : "shrub"; what.appendChild(el("span", "What it is")); what.appendChild(kind); r.insertBefore(what, r.firstChild);
      x.type = "button"; x.addEventListener("click", function () { r.remove(); sync(); }); r.appendChild(x); r.read = function () { return { x: val(inputs[0]), y: val(inputs[1]), w: val(inputs[2]), kind: kind.value }; };
      spots.appendChild(r);
    }
    function val(i) { return i.value.trim() === "" ? NaN : Number(i.value); }
    (m.spots || []).forEach(spot);
    var add = el("button", "+ Something else that stays (tree, shrub, patio)", "sh-btn"), go = el("button", m.width ? "Redraw my map" : "Draw my map", "primary");
    add.type = "button"; add.addEventListener("click", function () { if (spots.children.length < 8) { spot({ x: "", y: "", w: "" }); sync(); } });
    go.type = "submit"; err.setAttribute("role", "alert");
    [grid, about, spots, add, err, go].forEach(function (n) { f.appendChild(n); });
    f.addEventListener("submit", function (e) {
      e.preventDefault();
      var on = f2.walk.value === "yes", got = { width: val(f2.width), depth: val(f2.depth), drive: { side: f2.side.value, width: f2.side.value === "none" ? 0 : val(f2.dw) },
        walk: { on: on, left: on ? val(f2.wl) : 0, width: on ? val(f2.ww) : 0 }, lawn: { width: f2.lawn.value.trim() === "" ? 0 : val(f2.lawn) }, strip: { depth: f2.strip.value.trim() === "" ? 0 : val(f2.strip) }, spots: Array.prototype.map.call(spots.children, function (r) { return r.read(); }) };
      err.textContent = problem(got);
      if (!err.textContent) { done(got); }
    });
    f.addEventListener("input", function () { err.textContent = ""; });
    sync();
    return f;
  }

  // The plan's quantities follow the measured beds, so the page loads again with their size.
  function beds(id) { var m = saved(id); return m ? yard(m).sqft : 0; }
  // Why a plan has no map (a yard with a name of its own, "Main yard", goes by what its photo shows), in words for the homeowner. Empty when it has one.
  function missing(p) {
    var pr = p.prefs || {}, area = pr.area === "other" && pr.photo_area ? pr.photo_area : pr.area, list = (p.shopping || {}).plants || [];
    if (area !== "front") { return "The planting map works for front yards for now: it measures from the house wall to the sidewalk. For this yard, use the shopping list's spacing and the design picture."; }
    return list.length ? "" : "There are no new plants on this design's shopping list, so there is nothing to put on a map.";
  }
  function mount(box, p, sample) {
    var m = sample ? p.yard : saved(p.id);
    if (sample) {
      var note = el("p", "This is the example yard, with made-up measurements. For a map of your own front yard, open one of your designs, choose “Open my project plan”, and type a few tape measurements there. ", "pg-progress"), own = el("a", "Go to my designs");
      own.href = "/design.html"; note.appendChild(own); box.appendChild(note);
    } else if (!m) {
      box.appendChild(el("p", "Take a tape measure outside for ten minutes. A few measurements give you a map to scale, with a spot for every plant. Your shopping list then follows your real bed size.", "pg-progress"));
    }
    if (m) { show(box, m, p); }
    if (sample) { return; }
    var f = form(m, function (got) {
      got.at = Date.now();
      if (!store(p.id, got)) { f.querySelector(".form-status").textContent = "This browser doesn't let us keep your measurements. Try a normal window, not a private one."; return; }
      try { sessionStorage.setItem("yv_to_map", "1"); } catch (e) { /* the page opens at the top */ }
      f.querySelector("button.primary").disabled = true;
      send(p.id, got).then(function () { window.location.reload(); });
    });
    if (m) { var d = el("details", null, "pg-more pm-change"); d.appendChild(el("summary", "Change measurements and redraw")); d.appendChild(f); box.appendChild(d); } else { box.appendChild(f); }
    try { if (sessionStorage.getItem("yv_to_map")) { sessionStorage.removeItem("yv_to_map"); setTimeout(function () { box.parentNode.scrollIntoView(); }, 0); } } catch (e) { /* stay at the top */ }
  }

  window.YardVizMap = { grown: grown, layout: layout, draw: draw, colors: colors, saved: saved, adopt: adopt, load: load, SIDEWALK: SIDEWALK, yard: yard, problem: problem, place: place, mapped: mapped, fromPicture: fromPicture, extras: extras, show: show, mount: mount, missing: missing, fit: fit, beds: beds, start: start, fewer: fewer, sketch: sketch };
})();
