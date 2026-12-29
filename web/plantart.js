// Small drawings for the printable plan (ADR-0061): a plant drawn from what our list knows (kind, leaf and flower color), material icons,
// and cross-sections. Drawn in code: no picture files, no model call. Text never comes from a design, so nothing needs escaping.
(function () {
  "use strict";
  var FLOWERS = { purple: "#8C6BC8", blue: "#5F86D0", pink: "#E07BA8", red: "#D64A3C", orange: "#EE8A2E", yellow: "#F2BE3E", white: "#FFFFFF", green: "#A9C75A", tan: "#D3B47C" };
  var LEAVES = { green: "#4F9562", dark: "#2F6E48", gray: "#94B09B", blue: "#6E9C98", red: "#87465C" };
  var GROUND = "#E3D3BC";

  function svg(w, h, inside, label) {
    var box = document.createElement("div");
    box.innerHTML = '<svg viewBox="0 0 ' + w + " " + h + '" xmlns="http://www.w3.org/2000/svg" ' + (label ? 'role="img"' : 'aria-hidden="true"') + ">" + inside + "</svg>";
    var n = box.firstChild;
    if (label) { n.setAttribute("aria-label", label); }
    return n;
  }
  function r1(n) { return Math.round(n * 10) / 10; }
  function dot(x, y, r, fill, more) { return '<circle cx="' + r1(x) + '" cy="' + r1(y) + '" r="' + r + '" fill="' + fill + '"' + (more || "") + "/>"; }
  function line(d, color, w) { return '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="' + w + '" stroke-linecap="round"/>'; }
  function rect(x, y, w, h, fill, rx) { return '<rect x="' + r1(x) + '" y="' + r1(y) + '" width="' + r1(w) + '" height="' + r1(h) + '" fill="' + fill + '"' + (rx ? ' rx="' + rx + '"' : "") + "/>"; }
  function bloom(x, y, r, color) { return dot(x, y, r, color, color === FLOWERS.white ? ' stroke="#B9C7BC" stroke-width="0.8"' : ""); }

  // Several blobs of leaves with flowers scattered on top.
  function mound(blobs, spots, leaf, flower) {
    return blobs.map(function (b, i) { return '<ellipse cx="' + b[0] + '" cy="' + b[1] + '" rx="' + b[2] + '" ry="' + b[3] + '" fill="' + leaf + '"' + (i % 2 ? ' opacity="0.82"' : "") + "/>"; }).join("") +
      (flower ? spots.map(function (s) { return bloom(s[0], s[1], s[2] || 2.6, flower); }).join("") : "");
  }
  function stems(tops, base, leaf, flower, spike) {
    return tops.map(function (t) {
      var x0 = 60 + (t[0] - 60) * 0.25, out = line("M" + r1(x0) + " " + base + " Q" + r1(x0) + " " + r1((base + t[1]) / 2) + " " + t[0] + " " + t[1], leaf, 2);
      out += '<ellipse cx="' + r1((x0 + t[0]) / 2) + '" cy="' + r1((base + t[1]) / 2 + 8) + '" rx="7" ry="2.6" fill="' + leaf + '" transform="rotate(' + (t[0] < 60 ? 28 : -28) + " " + r1((x0 + t[0]) / 2) + " " + r1((base + t[1]) / 2 + 8) + ')"/>';
      if (!flower) { return out + '<ellipse cx="' + t[0] + '" cy="' + t[1] + '" rx="4" ry="7" fill="' + leaf + '"/>'; }
      if (spike) { return out + [0, 5, 10, 15].map(function (d, i) { return bloom(t[0] + (60 - t[0]) * d / 160, t[1] + d, 2 + i * 0.6, flower); }).join(""); }
      return out + [0, 72, 144, 216, 288].map(function (a) { return bloom(t[0] + 4 * Math.cos(a / 57.3), t[1] + 4 * Math.sin(a / 57.3), 2.9, flower); }).join("") + dot(t[0], t[1], 2.4, flower === FLOWERS.yellow ? "#B9772A" : "#F2BE3E");
    }).join("");
  }
  var DRAW = {
    tree: function (l, f) {
      return line("M60 84 L60 50 M60 62 L48 46 M60 58 L73 42", "#8A6A4F", 4) +
        mound([[60, 26, 26, 18], [40, 38, 18, 13], [80, 37, 18, 13], [60, 40, 20, 12]], [[44, 30], [55, 18], [66, 28], [78, 32], [35, 40], [58, 40], [84, 42], [70, 16], [50, 45], [71, 44]], l, f);
    },
    shrub: function (l, f) {
      return mound([[60, 62, 30, 22], [38, 68, 19, 16], [83, 68, 19, 16]], [[60, 45], [46, 54], [74, 52], [32, 62], [58, 60], [88, 62], [42, 71], [72, 68], [96, 71]], l, f);
    },
    groundcover: function (l, f) {
      return mound([[60, 77, 46, 8], [36, 74, 20, 8], [80, 74, 24, 8], [58, 72, 18, 8]], [[26, 71], [38, 68], [50, 66], [62, 66], [74, 68], [86, 68], [98, 73], [46, 76], [68, 76]], l, f);
    },
    perennial: function (l, f, spike) { return stems([[32, 44], [46, 30], [60, 22], [74, 31], [88, 43]], 84, l, f, spike); },
    annual: function (l, f, spike) { return stems([[36, 54], [50, 42], [66, 40], [82, 53]], 84, l, f, spike); },
    grass: function (l, f) {
      var out = "";
      [-42, -33, -24, -14, -5, 5, 14, 24, 33, 42].forEach(function (d) { out += line("M" + (60 + d * 0.12) + " 84 Q" + (60 + d * 0.5) + " " + (34 + Math.abs(d) * 0.3) + " " + (60 + d) + " " + (44 + Math.abs(d) * 0.7), l, 2.4); });
      return out + (f ? [-20, -7, 7, 20].map(function (d) { return line("M60 80 Q" + (60 + d * 0.6) + " 46 " + (60 + d) + " 26", l, 1.4) + line("M" + (60 + d) + " 26 L" + (60 + d * 0.86) + " 38", f, 4); }).join("") : "");
    },
    succulent: function (l, f) {
      return (f ? line("M60 70 L60 24", l, 2.4) + [24, 31, 38].map(function (y, i) { return bloom(60 - 4 - i, y + 2, 3, f) + bloom(64 + i, y, 3, f); }).join("") : "") +
        [-78, -54, -28, 28, 54, 78, 0].map(function (a) { return '<path d="M60 84 C52 70 54 56 60 44 C66 56 68 70 60 84" fill="' + l + '" stroke="#fff" stroke-width="1" transform="rotate(' + a + ' 60 82)"/>'; }).join("");
    },
    vine: function (l, f) {
      return line("M42 84 L42 14 M78 84 L78 14 M42 28 L78 28 M42 48 L78 48 M42 68 L78 68", "#C7A986", 2.4) + line("M58 84 C34 66 86 56 58 40 C40 30 70 22 64 12", l, 3) +
        mound([[46, 66, 9, 6], [74, 56, 10, 6], [50, 38, 10, 7], [70, 26, 10, 6], [62, 14, 9, 6]], [[44, 62], [77, 53], [50, 34], [72, 23], [62, 11], [66, 45]], l, f);
    },
    sprig: function (l) {
      return line("M60 84 L60 26", l, 2.4) + [[0, 70], [1, 60], [0, 50], [1, 40]].map(function (p) {
        return '<ellipse cx="' + (p[0] ? 71 : 49) + '" cy="' + (p[1] - 4) + '" rx="12" ry="5" fill="' + l + '" transform="rotate(' + (p[0] ? -28 : 28) + " " + (p[0] ? 71 : 49) + " " + (p[1] - 4) + ')"/>';
      }).join("") + '<ellipse cx="60" cy="24" rx="5" ry="11" fill="' + l + '"/>';
    }
  };
  DRAW.lawn = DRAW.grass;

  function plant(look) {
    look = look || {};
    var draw = Object.prototype.hasOwnProperty.call(DRAW, look.kind) ? DRAW[look.kind] : DRAW.sprig;
    return svg(120, 90, '<ellipse cx="60" cy="85" rx="50" ry="4" fill="' + GROUND + '"/>' + draw(LEAVES[look.leaf] || LEAVES.green, FLOWERS[look.flower] || "", !!look.spike));
  }

  // What the shopping list usually names, by the first match. Anything else gets the wheelbarrow.
  var ICONS = [
    [/mulch|wood chip|bark/i, rect(6, 26, 36, 14, "#A9744F", 6) + dot(16, 26, 7, "#8F5E3C") + dot(27, 22, 8, "#A9744F") + dot(35, 28, 6, "#8F5E3C")],
    [/drip|irrigation|controller|emitter|sprinkler/i, line("M5 16 L43 16", "#4B5B52", 4) + ["12", "24", "36"].map(function (x) { return '<path d="M' + x + " 23 q5 7 0 11 q-5 -4 0 -11" + '" fill="#5F9CC9"/>'; }).join("")],
    [/edging|border|bender/i, line("M6 34 Q18 12 42 16", "#7C5A45", 5) + line("M8 41 Q20 20 43 23", "#7DAE87", 3)],
    [/gravel|granite|rock\b|crushed|pebble|\bdg\b|sand/i, dot(14, 33, 7, "#B9AE9D") + dot(28, 34, 8, "#CFC4B2") + dot(38, 30, 6, "#A89C8A") + dot(21, 23, 7, "#CFC4B2") + dot(32, 21, 6, "#B9AE9D")],
    [/flagstone|paver|stone|brick|concrete|boulder/i, rect(5, 12, 17, 12, "#BFB3A2", 3) + rect(25, 9, 18, 14, "#A89C8A", 3) + rect(6, 27, 20, 13, "#A89C8A", 3) + rect(29, 26, 14, 14, "#CFC4B2", 3)],
    [/compost|soil|amendment/i, '<path d="M10 14 h28 l3 28 h-34 z" fill="#8A6A4F"/>' + dot(24, 28, 6, "#7DAE87")],
    [/fabric|cardboard|barrier/i, rect(8, 14, 30, 24, "#C9CFC8", 2) + dot(38, 26, 6, "#A7B0A8")],
    [/light/i, line("M24 42 L24 22", "#4B5B52", 3) + dot(24, 16, 8, "#F2C14E")]
  ];
  function material(name) {
    var hit = ICONS.filter(function (i) { return i[0].test(name); })[0];
    return svg(48, 48, hit ? hit[1] : '<path d="M8 16 h28 l-6 15 h-16 z" fill="#4F9562"/>' + dot(18, 37, 5, "#4B5B52") + line("M36 16 L44 11", "#4B5B52", 3));
  }

  var FILL = { soil: "#B08D6C", base: "#A79C8D", sand: "#EAD7A4", granite: "#D9AE78", gravel: "#C8BEB0", paver: "#8F9A9C", stone: "#9C8F7E", chips: "#9A6B46", cardboard: "#D2B48C", compost: "#6B4B34" };
  function speckle(x, y, w, h, kind) {
    if (!/base|gravel|chips|granite/.test(kind)) { return ""; }
    var out = "", i, n = Math.round(w * h / 170);
    for (i = 0; i < n; i += 1) { out += dot(x + 4 + (i * 47) % (w - 8), y + 3 + (i * 29) % Math.max(1, h - 5), kind === "granite" ? 0.9 : 1.8, i % 2 ? "#ffffff66" : "#00000022"); }
    return out;
  }
  // A cut through the ground, to scale: layers from the top down, each [name, inches, kind]. `jointed` draws separate stones.
  function section(layers, label) {
    var PX = 11, x = 26, w = 176, y = 22, out = "", total = layers.reduce(function (n, l) { return n + l[1]; }, 0) * PX, h = y + total + 20;
    out += rect(0, y + 4, 228, h - y - 4, FILL.soil) + rect(0, y - 1, x - 5, 6, "#7DAE87", 2) + rect(x + w + 5, y - 1, 21, 6, "#7DAE87", 2);
    layers.forEach(function (l) {
      var t = l[1] * PX, k = l[2], i;
      if (k === "paver" || k === "stone") {
        out += rect(x, y, w, t, FILL.sand);
        var widths = k === "paver" ? [43, 43, 43, 43] : [52, 35, 47, 38], at = x;
        for (i = 0; i < 4; i += 1) { out += rect(at, y, widths[i], t, FILL[k], 3); at += widths[i] + 1.33; }
      } else { out += rect(x, y, w, t, FILL[k]) + speckle(x, y, w, t, k); }
      y += t;
    });
    out += rect(x - 5, 18, 5, 4 * PX, "#5B4636", 1) + rect(x + w, 18, 5, 4 * PX, "#5B4636", 1);
    return svg(228, h, out, label);
  }
  // Stepping stones from above.
  function stepping(label) {
    return svg(228, 92, rect(0, 0, 228, 92, "#CFE3CD") + [[34, 50, -6], [88, 42, 5], [142, 50, -4], [196, 42, 7]].map(function (s) {
      return '<rect x="' + (s[0] - 23) + '" y="' + (s[1] - 21) + '" width="46" height="42" rx="11" fill="#9C8F7E" transform="rotate(' + s[2] + " " + s[0] + " " + s[1] + ')"/>';
    }).join(""), label);
  }
  function hole() {
    return svg(228, 118, rect(0, 40, 228, 78, FILL.soil) + '<path d="M44 40 L62 96 L166 96 L184 40 Z" fill="#C9A987"/>' + rect(28, 32, 54, 9, FILL.chips, 3) + rect(146, 32, 54, 9, FILL.chips, 3) +
      '<path d="M88 32 L93 96 L135 96 L140 32 Z" fill="#6B4B34"/>' + mound([[114, 13, 27, 12], [97, 18, 13, 9], [131, 18, 13, 9]], [], LEAVES.green, "") + line("M114 32 L114 18", "#8A6A4F", 4) +
      line("M46 108 L182 108", "#fff", 1.5) + line("M50 105 L46 108 L50 111 M178 105 L182 108 L178 111", "#fff", 1.5),
      "A planting hole twice as wide as the pot. The plant sits slightly high and the mulch stays clear of the stem.");
  }
  var EDGE = {
    steel: rect(38, 12, 3, 30, "#8A5A3C"), aluminum: rect(38, 12, 4, 30, "#B8C0C4"),
    plastic: rect(38, 14, 4, 28, "#39453E") + dot(40, 14, 4, "#39453E"), brick: rect(28, 14, 24, 13, "#B5694D", 2) + rect(26, 28, 28, 5, FILL.sand)
  };
  function edge(kind) { return svg(80, 48, rect(0, 20, 80, 28, FILL.soil) + rect(0, 15, 36, 6, "#7DAE87", 2) + rect(44, 16, 36, 6, FILL.chips, 2) + EDGE[kind]); }

  var G = "#4F9562", D = "#4B5B52", CLAY = "#B0472A", SUN = "#F2C14E", WATER = "#5F9CC9";
  var STEP = {
    city: rect(9, 6, 26, 34, "#fff", 3) + '<rect x="9" y="6" width="26" height="34" rx="3" fill="none" stroke="' + D + '" stroke-width="2"/>' + line("M15 15 H29 M15 22 H29", "#B9C7BC", 2.5) + dot(33, 34, 9, G) + line("M29 34 l3 3 l6 -6", "#fff", 2.5),
    "811": rect(4, 14, 40, 20, SUN, 5) + '<text x="24" y="29.5" text-anchor="middle" font-size="15" font-weight="800" fill="#4B3700">811</text>' + line("M12 34 V43 M36 34 V43", D, 3),
    measure: line("M4 36 H44", SUN, 9) + line("M10 33 V38 M17 33 V36 M24 33 V38 M31 33 V36 M38 33 V38", D, 1.6) + line("M6 22 Q16 4 26 16 T44 12", G, 3.5),
    water: '<path d="M5 22 L18 10 L31 22 V34 H5 Z" fill="#D9CDBB"/>' + line("M4 36 L45 42", "#8A6A4F", 3) + '<path d="M39 18 q7 10 0 15 q-7 -5 0 -15" fill="' + WATER + '"/>',
    lawn: rect(4, 24, 40, 7, "#7DAE87", 2) + rect(4, 31, 40, 10, "#B08D6C", 2) + line("M14 24 V15 M22 24 V12 M30 24 V16", G, 3) + line("M34 34 L42 6", D, 3),
    path: '<path d="M16 44 C10 30 34 24 26 6 L36 6 C46 26 26 32 34 44 Z" fill="#C8BEB0"/>' + line("M15 44 C9 30 33 24 25 6 M35 44 C27 32 47 26 37 6", "#7C5A45", 2.4),
    drip: line("M4 14 H44", D, 4) + ["12", "24", "36"].map(function (x) { return '<path d="M' + x + " 21 q6 8 0 13 q-6 -5 0 -13" + '" fill="' + WATER + '"/>'; }).join(""),
    layout: [10, 24, 38].map(function (x) { return '<path d="M' + (x - 6) + " 28 h12 l-2 12 h-8 z" + '" fill="' + CLAY + '"/>' + dot(x, 21, 6.5, G); }).join(""),
    plant: '<path d="M4 34 H14 Q24 50 34 34 H44 V44 H4 Z" fill="#B08D6C"/>' + line("M24 38 V18", G, 3) + '<ellipse cx="17" cy="19" rx="8" ry="4.5" fill="' + G + '" transform="rotate(28 17 19)"/><ellipse cx="31" cy="15" rx="8" ry="4.5" fill="' + G + '" transform="rotate(-28 31 15)"/>',
    mulch: ICONS[0][1]
  };
  function step(key) { return svg(48, 48, STEP[key]); }

  window.YardVizArt = { step: step, plant: plant, material: material, section: section, stepping: stepping, hole: hole, edge: edge, FILL: FILL };
})();
