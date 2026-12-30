// Drawn plants, stones and ground for the planting map (ADR-0062). Every leaf is drawn in code from the kind of plant and its colors on our list:
// no picture files, no model call, nothing copied. Markup is built here only, from numbers and fixed words; no text from a design comes in.
(function () {
  "use strict";
  var FLOWERS = { purple: "#8A66CC", blue: "#5B86DA", pink: "#E777A8", red: "#DA4634", orange: "#F08A2C", yellow: "#F5C63C", white: "#FFFFFF", green: "#B9D36A", tan: "#DDBF8B" };
  var LEAVES = { green: "#4E9A3A", dark: "#2F7A35", gray: "#8AA583", blue: "#5F9488", red: "#A32C38" };
  var LONG = { tree: 1, shrub: 1, groundcover: 1, perennial: 1, annual: 1, grass: 1, succulent: 1 };

  function dice(seed) { var s = 7; String(seed).split("").forEach(function (c) { s = (s * 31 + c.charCodeAt(0)) % 2147483647; }); s = s || 7; return function (a, b) { s = s * 16807 % 2147483647; return a + (b - a) * s / 2147483647; }; }
  function n1(n) { return Math.round(n * 10) / 10; }
  // Lighter above 0, darker below.
  function shade(hex, by) {
    var v = [1, 3, 5].map(function (i) { return parseInt(hex.substr(i, 2), 16); });
    return "#" + v.map(function (c, i) { var t = by > 0 ? c + (255 - c) * by * [0.85, 1, 0.45][i] : c * (1 + by * [1, 0.85, 1][i]); return ("0" + Math.round(Math.max(0, Math.min(255, t))).toString(16)).slice(-2); }).join("");
  }
  function leaf(x, y, long, wide, turn) {
    var c = Math.cos(turn), s = Math.sin(turn), p = function (a, b) { return n1(x + a * c - b * s) + " " + n1(y + a * s + b * c); };
    return "M" + p(0, 0) + "Q" + p(long * 0.45, -wide) + " " + p(long, 0) + "Q" + p(long * 0.45, wide) + " " + p(0, 0) + "Z";
  }
  // A dome of leaves: dark ones first at the back and below, light ones last where the sun hits, upper left.
  function dome(R, cx, cy, rx, ry, count, long, wide, color, flat) {
    var tones = [-0.62, -0.42, -0.22, 0, 0.2, 0.42], paths = tones.map(function () { return ""; }), i, a, d, x, y, lit, k;
    for (i = 0; i < count; i += 1) {
      a = R(0, Math.PI * 2); d = Math.sqrt(R(0, 1)); x = d * Math.cos(a); y = d * Math.sin(a);
      if (flat && y > 0.55) { y = 0.55 - R(0, 0.25); }
      lit = 0.5 - 0.42 * y - 0.22 * x + R(-0.24, 0.24); k = Math.max(0, Math.min(5, Math.floor(lit * 6)));
      paths[k] += leaf(cx + x * rx, cy + y * ry, long * R(0.75, 1.2), wide, Math.atan2(y * ry - ry * 0.35, x * rx) + R(-0.8, 0.8));
    }
    return '<ellipse cx="' + n1(cx) + '" cy="' + n1(cy + (flat ? -ry * 0.05 : 0)) + '" rx="' + n1(rx * 0.93) + '" ry="' + n1(ry * (flat ? 0.72 : 0.92)) + '" fill="' + shade(color, -0.6) + '"/>' +
      paths.map(function (p, j) { return p ? '<path d="' + p + '" fill="' + shade(color, tones[j]) + '"/>' : ""; }).join("");
  }
  function flower(x, y, r, color) {
    var out = "", a, i;
    for (i = 0; i < 5; i += 1) { a = i * 1.257 - 0.5; out += '<circle cx="' + n1(x + r * 0.62 * Math.cos(a)) + '" cy="' + n1(y + r * 0.62 * Math.sin(a)) + '" r="' + n1(r * 0.52) + '" fill="' + (i % 2 ? color : shade(color, -0.12)) + '"/>'; }
    return out + '<circle cx="' + n1(x) + '" cy="' + n1(y) + '" r="' + n1(r * 0.3) + '" fill="' + (color === FLOWERS.yellow ? "#A86A1C" : "#F6D25A") + '"/>';
  }
  function spike(x, y, long, r, color) {
    var out = "", i, n = 6;
    for (i = 0; i < n; i += 1) { out += '<ellipse cx="' + n1(x + (i % 2 ? r * 0.35 : -r * 0.35)) + '" cy="' + n1(y + long * i / n) + '" rx="' + n1(r * (0.45 + 0.1 * i)) + '" ry="' + n1(long / n * 0.75) + '" fill="' + shade(color, i % 2 ? 0.18 : -0.1) + '"/>'; }
    return out;
  }
  function limb(d, w, color) { return '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="' + w + '" stroke-linecap="round"/>'; }

  // Each plant is 100 wide with its foot at 0,0 and grows up (negative y). [markup, height]
  var DRAW = {
    tree: function (R, l, f, spiky, early) {
      var out = "", wood = "#7A5539", i, a, x, y;
      [["M-3 0C-4 -18 -8 -30 -24 -48", 5], ["M0 0C-1 -20 2 -34 1 -58", 6], ["M3 0C5 -16 12 -30 27 -46", 5], ["M-8 -26C-14 -34 -12 -44 -10 -56", 3], ["M9 -24C14 -34 13 -42 14 -54", 3]].forEach(function (b) { out += limb(b[0], b[1], wood) + limb(b[0], b[1] * 0.35, "#B98D63"); });
      [[-27, -52, 22, 15], [28, -51, 22, 15], [0, -56, 26, 17], [-17, -70, 23, 15], [19, -70, 23, 15], [1, -83, 21, 13]].forEach(function (b) { out += dome(R, b[0], b[1], b[2], b[3], 105, 7.5, 1.9, l); });
      if (f) { for (i = 0; i < (early ? 420 : 46); i += 1) { a = R(0, 6.28); x = 43 * Math.sqrt(R(0, 1)) * Math.cos(a); y = -66 + 24 * Math.sqrt(R(0, 1)) * Math.sin(a); out += early ? '<ellipse cx="' + n1(x) + '" cy="' + n1(y) + '" rx="' + n1(R(1.2, 2)) + '" ry="' + n1(R(1.6, 2.8)) + '" fill="' + shade(f, i % 3 ? (i % 3 === 1 ? -0.18 : 0) : 0.25) + '"/>' : flower(x, y, 2.3, f); } }      // early: a redbud is a cloud of tiny flowers before its leaves are out
      return [out, 98];
    },
    shrub: function (R, l, f, spiky) {
      var out = dome(R, 0, -33, 47, 36, 430, 8, 2.1, l, true), i, a, d;
      if (f) { for (i = 0; i < 26; i += 1) { a = R(3.3, 6.1); d = R(0.35, 0.98); out += spiky ? spike(46 * d * Math.cos(a), -36 + 36 * d * Math.sin(a) - 7, 9, 2.6, f) : flower(44 * d * Math.cos(a), -34 + 33 * d * Math.sin(a), 3.6, f); } }
      return [out, 74];
    },
    groundcover: function (R, l, f) {
      var out = dome(R, -20, -12, 29, 12, 170, 11, 1.8, l, true) + dome(R, 21, -11, 28, 11, 170, 11, 1.8, l, true) + dome(R, 0, -15, 31, 14, 200, 11, 1.8, l, true), i;
      if (f) { for (i = 0; i < 24; i += 1) { var x = R(-43, 43); out += flower(x, -8 - R(0, 17) * Math.sqrt(1 - x * x / 2300), 2.6, f); } }
      return [out, 32];
    },
    perennial: function (R, l, f, spiky) {
      var out = "", i, x, y, stems = "", heads = [];
      for (i = 0; i < 19; i += 1) { x = R(-40, 40); y = -46 - R(0, 24) * (1 - Math.abs(x) / 60); stems += "M" + n1(x * 0.35) + " -8Q" + n1(x * 0.5) + " " + n1(y * 0.6) + " " + n1(x) + " " + n1(y); heads.push([x, y]); }
      out += '<path d="' + stems + '" fill="none" stroke="' + shade(l, -0.25) + '" stroke-width="1.3"/>' + dome(R, 0, -22, 42, 25, 260, 13, 2.2, l, true);
      heads.sort(function (a, b) { return a[1] - b[1]; }).forEach(function (h) { out += !f ? '<path d="' + leaf(h[0], h[1] + 6, 12, 2.4, -1.57) + '" fill="' + shade(l, 0.2) + '"/>' : spiky ? spike(h[0], h[1] - 9, 18, 3.6, f) : flower(h[0], h[1], 5.6, f); });
      return [out, 82];
    },
    grass: function (R, l, f) {
      var tones = [-0.5, -0.3, -0.1, 0.12, 0.35], paths = ["", "", "", "", ""], out = "", i, x, h;
      for (i = 0; i < 210; i += 1) {
        x = R(-50, 50); h = R(30, 70) * (1 - Math.abs(x) / 130);
        paths[i % 5] += "M" + n1(x * 0.12) + " 0Q" + n1(x * 0.4) + " " + n1(-h * 1.25) + " " + n1(x) + " " + n1(-h * (1 - Math.abs(x) / 85)) + "Q" + n1(x * 0.41) + " " + n1(-h * 1.17) + " " + n1(x * 0.12 + 1.2) + " 0Z";
      }
      out = paths.map(function (p, k) { return '<path d="' + p + '" fill="' + shade(l, tones[k]) + '"/>'; }).join("");
      out += dome(R, 0, -3, 11, 6, 40, 9, 1, shade(l, -0.35), true);
      if (f) { for (i = 0; i < 13; i += 1) { x = R(-34, 34); h = R(62, 84); out += limb("M" + n1(x * 0.15) + " -10Q" + n1(x * 0.4) + " " + n1(-h * 0.7) + " " + n1(x) + " " + n1(-h), 0.9, shade(f, -0.3)) + '<path d="' + leaf(x * 0.86, -h * 0.84, 20, 3, Math.atan2(-h * 0.3, x * 0.3)) + '" fill="' + shade(f, R(-0.1, 0.35)) + '"/>'; } }
      return [out, 86];
    },
    succulent: function (R, l) {
      var out = "", blades = [];
      [-86, 86, -70, 70, -54, 54, -40, 40, -26, 26, -13, 13, 0].forEach(function (a, i) { blades.push([a, 50 + i * 1.6]); });
      blades.forEach(function (b) {
        var t = (b[0] - 90) / 57.3, w = 6.5, c = Math.cos(t), s = Math.sin(t), tip = n1(b[1] * c) + " " + n1(b[1] * s - 4), at = function (k, off) { return n1(b[1] * k * c - off * s) + " " + n1(b[1] * k * s + off * c - 4); };
        out += '<path d="M' + at(0, 3) + "Q" + at(0.45, w) + " " + tip + "Q" + at(0.45, 0) + " " + at(0, 0) + 'Z" fill="' + shade(l, -0.35) + '"/><path d="M' + at(0, -3) + "Q" + at(0.45, -w) + " " + tip + "Q" + at(0.45, 0) + " " + at(0, 0) + 'Z" fill="' + shade(l, 0.22) + '"/>';
      });
      return [out, 74];
    }
  };
  DRAW.annual = DRAW.perennial;

  function plant(look, seed) {
    look = look || {};
    var kind = LONG[look.kind] === 1 && Object.prototype.hasOwnProperty.call(LONG, look.kind) ? look.kind : "shrub";
    var out = DRAW[kind](dice(seed), LEAVES[look.leaf] || LEAVES.green, FLOWERS[look.flower] || "", !!look.spike, /^(February|March)/.test(look.months));
    return { markup: out[0], height: out[1], kind: kind };
  }

  function boulder(R, w) {
    var h = w * 0.62;
    return '<path d="M' + [[-0.5, 0], [-0.47, -0.42], [-0.26, -0.8], [0.06, -1], [0.34, -0.78], [0.5, -0.3], [0.47, 0]].map(function (p) { return n1(p[0] * w + R(-0.02, 0.02) * w) + " " + n1(p[1] * h); }).join("L") + 'Z" fill="#8F8577" stroke="#5E564B" stroke-width="0.8" stroke-linejoin="round"/>' +
      '<path d="M' + n1(-0.44 * w) + " " + n1(-0.42 * h) + "L" + n1(-0.25 * w) + " " + n1(-0.78 * h) + "L" + n1(0.05 * w) + " " + n1(-0.97 * h) + "L" + n1(0.1 * w) + " " + n1(-0.55 * h) + "L" + n1(-0.2 * w) + " " + n1(-0.35 * h) + 'Z" fill="#C2B8A8"/><path d="M' + n1(0.1 * w) + " " + n1(-0.55 * h) + "L" + n1(0.05 * w) + " " + n1(-0.97 * h) + "L" + n1(0.33 * w) + " " + n1(-0.76 * h) + 'Z" fill="#A89D8D"/>';
  }
  // A path light, 100 tall.
  function light() {
    return '<circle cx="0" cy="-84" r="34" fill="#FFD98A" opacity="0.35"/><rect x="-9" y="-100" width="18" height="100" rx="2" fill="#2E2A27"/><rect x="-7" y="-94" width="14" height="24" fill="#FFE9B0"/><rect x="-7" y="-86" width="14" height="10" fill="#FFC65C"/>';
  }

  // Ground that repeats: one 72 x 72 tile each.
  var GROUND = {
    mulch: ["#7B4F33", ["#5B3722", "#93633F", "#A97850", "#6A4229"], 150, "chip"], dark: ["#4C5054", ["#34373B", "#686D72", "#7F858A", "#3F4347"], 170, "stone"],
    gravel: ["#D3C7B4", ["#B7A992", "#E8DFCF", "#C6B9A4", "#F3ECDF"], 170, "stone"], granite: ["#D9B27F", ["#C39A66", "#E9CB9F", "#CFA673"], 240, "grain"],
    lawn: ["#7DB45A", ["#5F9A41", "#94C870", "#6EA84D", "#A8D585"], 210, "blade"], concrete: ["#CFCFCB", ["#C2C2BE", "#DADAD6"], 120, "grain"], soil: ["#A58563", ["#8C6D4D", "#BA9B78"], 150, "grain"]
  };
  function ground(kind, id) {
    var g = GROUND[kind], R = dice(kind), out = "", i, x, y, t;
    for (i = 0; i < g[2]; i += 1) {
      x = R(0, 72); y = R(0, 72); t = R(0, 180);
      [[0, 0], [x > 66 ? -72 : 72, 0], [0, y > 66 ? -72 : 72]].forEach(function (o, k) {            // again at the other side, so tiles meet without a seam
        if (k && (k === 1 ? x > 6 && x < 66 : y > 6 && y < 66)) { return; }
        var X = n1(x + o[0]), Y = n1(y + o[1]), c = g[1][i % g[1].length];
        out += g[3] === "chip" ? '<rect x="' + X + '" y="' + Y + '" width="7" height="2.4" rx="1" fill="' + c + '" transform="rotate(' + n1(t) + " " + X + " " + Y + ')"/>'
          : g[3] === "stone" ? '<ellipse cx="' + X + '" cy="' + Y + '" rx="' + n1(2 + i % 3 * 0.6) + '" ry="' + n1(1.6 + i % 2 * 0.6) + '" fill="' + c + '" transform="rotate(' + n1(t) + " " + X + " " + Y + ')"/>'
          : g[3] === "blade" ? '<path d="M' + X + " " + Y + "l" + n1(t / 60 - 1.5) + ' -5" stroke="' + c + '" stroke-width="1.2"/>' : '<circle cx="' + X + '" cy="' + Y + '" r="0.8" fill="' + c + '"/>';
      });
    }
    return '<pattern id="' + id + '" width="72" height="72" patternUnits="userSpaceOnUse"><rect width="72" height="72" fill="' + g[0] + '"/>' + out + "</pattern>";
  }
  // Flat stones fitted together, or pavers in rows, in a strip x..x+w, y..y+h.
  function paving(kind, x, y, w, h) {
    var R = dice(kind + w + h), out = "", i, j;
    if (kind === "paver") {
      var ph = 10, pw = 20;
      for (j = 0; j * ph < h; j += 1) { for (i = -1; i * pw < w; i += 1) {
        var a = Math.max(0, i * pw + (j % 2) * pw / 2), b = Math.min(w, (i + 1) * pw + (j % 2) * pw / 2);
        if (b - a > 1) { out += '<rect x="' + n1(x + a + 0.4) + '" y="' + n1(y + j * ph + 0.4) + '" width="' + n1(b - a - 0.8) + '" height="' + n1(Math.min(ph, h - j * ph) - 0.8) + '" fill="' + shade("#B9A390", R(-0.16, 0.2)) + '"/>'; }
      } }
      return '<rect x="' + n1(x) + '" y="' + n1(y) + '" width="' + n1(w) + '" height="' + n1(h) + '" fill="#8D7C6C"/>' + out;
    }
    var cols = Math.max(2, Math.round(w / 24)), rows = Math.max(2, Math.round(h / 22)), at = [];
    for (j = 0; j <= rows; j += 1) { at.push([]); for (i = 0; i <= cols; i += 1) { at[j].push([x + w * i / cols + (i && i < cols ? R(-7, 7) : 0), y + h * j / rows + (j && j < rows ? R(-7, 7) : 0)]); } }
    for (j = 0; j < rows; j += 1) { for (i = 0; i < cols; i += 1) {
      var q = [at[j][i], at[j][i + 1], at[j + 1][i + 1], at[j + 1][i]], cx = (q[0][0] + q[2][0]) / 2, cy = (q[0][1] + q[2][1]) / 2;
      out += '<path d="M' + q.map(function (p) { return n1(p[0] + (cx - p[0]) * 0.07) + " " + n1(p[1] + (cy - p[1]) * 0.07); }).join("L") + 'Z" fill="' + shade("#D3B892", R(-0.12, 0.3)) + '" stroke="#A98F6C" stroke-width="1" stroke-linejoin="round"/>';
    } }
    return '<rect x="' + n1(x) + '" y="' + n1(y) + '" width="' + n1(w) + '" height="' + n1(h) + '" fill="#8E795C"/>' + out;
  }
  // Round stepping stones down the middle, on the bed's own ground.
  function stepping(x, y, w, h) {
    var n = Math.max(2, Math.round(h / (w * 0.72))), R = dice("step"), out = "", i;
    for (i = 0; i < n; i += 1) { out += '<rect x="' + n1(x + w * 0.13 + R(-2, 2)) + '" y="' + n1(y + h * (i + 0.1) / n) + '" width="' + n1(w * 0.74) + '" height="' + n1(h / n * 0.8) + '" rx="' + n1(w * 0.18) + '" fill="' + shade("#C9B497", R(-0.1, 0.2)) + '" stroke="#8E795C"/>'; }
    return out;
  }

  // The front of a house: a stand-in, not the visitor's own. `drive` and `door` are [x, width] in the drawing's units, or null.
  function house(x, w, y, drive, door, windows) {
    var H = 128, top = y - H, eave = y - 74, out = "";
    function r(a, b, c, d, fill, more) { out += '<rect x="' + n1(a) + '" y="' + n1(b) + '" width="' + n1(c) + '" height="' + n1(d) + '" fill="' + fill + '"' + (more || "") + "/>"; }
    r(x, eave, w, 74, "#EBDCC6"); r(x, y - 8, w, 8, "#BFB09A");
    out += '<path d="M' + n1(x - 6) + " " + eave + "L" + n1(x + 26) + " " + top + "L" + n1(x + w - 26) + " " + top + "L" + n1(x + w + 6) + " " + eave + 'Z" fill="#6E665F"/>';
    for (var i = 1; i < 6; i += 1) { var yy = top + i * (eave - top) / 6, inset = 26 - i * 32 / 6; out += '<path d="M' + n1(x + inset) + " " + n1(yy) + "H" + n1(x + w - inset) + '" stroke="#58514B" stroke-width="1.4"/>'; }
    r(x - 6, eave - 3, w + 12, 6, "#FFFFFF", ' stroke="#8B8577" stroke-width="0.8"');
    (windows || []).forEach(function (c) {
      r(c - 29, eave + 17, 58, 34, "#FFFFFF", ' stroke="#8B8577"'); [-26, 1.5].forEach(function (o) { r(c + o, eave + 20, 24.5, 28, "#7FA9BF"); out += '<path d="M' + n1(c + o + 3) + " " + n1(eave + 42) + "l14 -19h6l-16 22z" + '" fill="#fff" opacity="0.35"/>'; });
      r(c - 32, eave + 51, 64, 4, "#FFFFFF", ' stroke="#8B8577" stroke-width="0.6"');
    });
    if (drive) {
      var gw = Math.min(drive[1] * 0.88, 230), gx = drive[0] + (drive[1] - gw) / 2, gable = Math.min(34, gw * 0.24);
      out += '<path d="M' + n1(gx - 12) + " " + (eave + 2) + "L" + n1(gx + gw / 2) + " " + n1(eave - gable) + "L" + n1(gx + gw + 12) + " " + (eave + 2) + 'Z" fill="#EBDCC6" stroke="#FFFFFF" stroke-width="5"/>';
      r(gx - 3, eave + 11, gw + 6, 63, "#FFFFFF", ' stroke="#8B8577"'); r(gx, eave + 14, gw, 60, "#F4F1EA");
      for (i = 0; i < 4; i += 1) { for (var k = 0; k < Math.max(2, Math.round(gw / 36)); k += 1) { var cw = gw / Math.max(2, Math.round(gw / 36)); r(gx + k * cw + 3, eave + 16.5 + i * 14.6, cw - 6, 10.5, i ? "#E6E1D6" : "#A9C3CF", ' stroke="#C9C2B4" stroke-width="0.6"'); } }
    }
    if (door) {
      var c = door[0] + door[1] / 2;
      out += '<path d="M' + n1(c - 42) + " " + (eave + 2) + "L" + n1(c) + " " + (eave - 26) + "L" + n1(c + 42) + " " + (eave + 2) + 'Z" fill="#EBDCC6" stroke="#FFFFFF" stroke-width="5"/>';
      r(c - 34, eave + 3, 68, 71, "#CDBBA0"); r(c - 38, eave + 3, 8, 71, "#FFFFFF", ' stroke="#8B8577" stroke-width="0.6"'); r(c + 30, eave + 3, 8, 71, "#FFFFFF", ' stroke="#8B8577" stroke-width="0.6"');
      r(c - 15, eave + 12, 30, 56, "#FFFFFF"); r(c - 13, eave + 14, 26, 54, "#7A3F2A"); r(c - 9, eave + 19, 18, 18, "#5F2F1F"); r(c - 9, eave + 42, 18, 20, "#5F2F1F"); out += '<circle cx="' + n1(c + 9.5) + '" cy="' + (eave + 42) + '" r="1.8" fill="#F2C14E"/>';
      r(c - 36, y - 8, 72, 8, "#D8D3C8", ' stroke="#A39C8E" stroke-width="0.6"');
    }
    return out;
  }

  // Markup into a drawing. The only place that sets markup.
  function put(node, markup) {
    var box = document.createElement("div");
    box.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg">' + markup + "</svg>";
    while (box.firstChild.firstChild) { node.appendChild(box.firstChild.firstChild); }
    return node;
  }
  // A low stone wall seen a little from above, and a round stone fountain. Both centered on 0,0.
  function wall(long, deep) {
    var out = '<ellipse cy="' + n1(deep * 0.8) + '" rx="' + n1(long * 0.52) + '" ry="' + n1(deep * 0.45) + '" fill="#1B130B" opacity="0.25"/><rect x="' + n1(-long / 2) + '" y="' + n1(-deep / 2) + '" width="' + n1(long) + '" height="' + n1(deep * 1.25) + '" rx="2" fill="#8C7B66"/>', R = dice("wall"), x = -long / 2, w;
    while (x < long / 2 - 1) { w = Math.min(long / 2 - x, deep * R(0.8, 1.5)); out += '<rect x="' + n1(x + 0.6) + '" y="' + n1(deep * 0.12) + '" width="' + n1(Math.max(0.5, w - 1.2)) + '" height="' + n1(deep * 0.55) + '" rx="1.5" fill="' + shade("#B9A78F", R(-0.18, 0.15)) + '"/>'; x += w; }
    return out + '<rect x="' + n1(-long / 2 - 1) + '" y="' + n1(-deep / 2 - 1) + '" width="' + n1(long + 2) + '" height="' + n1(deep * 0.6) + '" rx="2" fill="#DCCFB8" stroke="#8C7B66"/>';
  }
  function fountain(wide) {
    var r = wide / 2;
    return [[1, 0.1, "#1B130B", 0.3], [1, 0, "#A79B88", 1], [0.86, -0.05, "#6FA9C4", 1], [0.5, -0.16, "#B9AD9A", 1], [0.4, -0.2, "#9CCBE0", 1]].map(function (e) { return '<ellipse cy="' + n1(r * e[1]) + '" rx="' + n1(r * e[0]) + '" ry="' + n1(r * e[0] * 0.55) + '" fill="' + e[2] + '" opacity="' + e[3] + '"/>'; }).join("") +
      '<path d="M0 ' + n1(-r * 0.2) + "V" + n1(-r * 0.75) + "M0 " + n1(-r * 0.75) + "Q" + n1(-r * 0.25) + " " + n1(-r * 0.8) + " " + n1(-r * 0.28) + " " + n1(-r * 0.25) + "M0 " + n1(-r * 0.75) + "Q" + n1(r * 0.25) + " " + n1(-r * 0.8) + " " + n1(r * 0.28) + " " + n1(-r * 0.25) + '" fill="none" stroke="#E8F5FB" stroke-width="' + n1(Math.max(1, r * 0.07)) + '" stroke-linecap="round"/>';
  }

  window.YardVizPics = { wall: wall, fountain: fountain, plant: plant, boulder: boulder, light: light, ground: ground, paving: paving, stepping: stepping, house: house, put: put, dice: dice };
})();
