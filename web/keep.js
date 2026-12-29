// "Keep these as they are?" and "Replace some plants" can name the same tree (v29.1, ADR-0056). This says which name goes with which plant.
// The server applies the same rule (services/app/area.py, kept_names); tests/test_v291.py runs both on the same cases.
(function () {
  "use strict";
  var KIND = /\b(tree|oak|pine|palm|redwood|maple|cedar|cypress|shrub|bush|hedge|rose|vine|cactus|succulent|grass|flower)(?:e?s)?\b/i;
  var SAME = { oak: "tree", pine: "tree", palm: "tree", redwood: "tree", maple: "tree", cedar: "tree", cypress: "tree", bush: "shrub", hedge: "shrub" };

  function kind(text) {
    var m = KIND.exec(String(text).split(/\b(?:by|near|beside|behind|under|at|in front|next to|along)\b/i)[0].replace(/bushes/i, "bush"));
    return m ? SAME[m[1].toLowerCase()] || m[1].toLowerCase() : "";
  }
  function side(text) {
    var left = /\bleft\b/i.test(text), right = /\bright\b/i.test(text);
    return left === right ? "" : left ? "left" : "right";
  }
  function middle(plant) {
    var xs = (plant.points || []).map(function (p) { return Number(p[0]); });
    return xs.length ? (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2 : 500;
  }
  // The plants a name on the keep list can mean: the same kind, and not on the other side of the photo.
  function meant(name, plants) {
    var k = kind(name), s = side(name);
    return !k ? [] : plants.filter(function (p) {
      return kind(p.label) === k && !(s === "left" && middle(p) > 550) && !(s === "right" && middle(p) < 450);
    });
  }
  // "gone": every plant it can mean is being replaced. "unsure": some are. "": none.
  function state(name, plants, isReplaced) {
    var all = meant(name, plants), out = all.filter(isReplaced);
    return !out.length ? "" : out.length === all.length ? "gone" : "unsure";
  }
  window.YVKeep = { meant: meant, state: state };
}());
