"""The planting map on a phone: the whole yard at once, and a drawing beside each question."""
import json

from test_v297 import WEB, needs_node, node


@needs_node
def test_the_whole_yard_view_names_every_kind_without_covered_numbers():
    got = node("""
var tags = [], s = 7, R = function (a, b) { s = (s * 16807) % 2147483647; return a + (b - a) * (s / 2147483647); };
for (var i = 0; i < 60; i += 1) { tags.push([R(80, 820), R(170, 460), String(i % 9 + 1)]); }
tags.push([430, 470, "10"]);                                       // on the word SIDEWALK
var big = M.fewer(tags, 860, 560, [430, 490]), low = 1e9;
big.forEach(function (a, i) { big.slice(0, i).forEach(function (b) { low = Math.min(low, Math.hypot(a[0] - b[0], a[1] - b[1])); }); });
var ten = big.filter(function (g) { return g[2] === "10"; })[0];
console.log(JSON.stringify([big.length, new Set(big.map(function (g) { return g[2]; })).size, low, Math.abs(ten[0] - 430) >= 91 || Math.abs(ten[1] - 490) >= 31]));""")
    assert got[1] == 10 and 10 <= got[0] < 61 and got[2] >= 38 and got[3], got

@needs_node
def test_each_question_has_its_own_drawing_that_follows_the_yard():
    got = node("""
var names = ["width", "depth", "side", "dw", "walk", "wl", "ww", "lawn", "strip", "spot"], all = {};
["left", "right", "none"].forEach(function (d) { all[d] = names.map(function (n) { return M.sketch(n, d, true); }); });
console.log(JSON.stringify([all.left, all.right, all.none, M.sketch("width", "none", false)]));""")
    left, right, none, bare = got
    assert len(set(left)) == 10 and all("#C2410C" in s for s in left + right)
    assert all(a != b for a, b in zip(left, right)) and none[0] != bare and "NaN" not in json.dumps(got) and "undefined" not in json.dumps(got)

def test_the_phone_view_stays_off_the_printed_page():
    css = (WEB / "styles.css").read_text()
    assert ".pm-big { display: none; }" in css
    screen = css.split("@media screen {")[1].split("\n}")[0]
    assert ".pm-whole .pm-big { display: inline; }" in screen and ".pm-whole .pm-small { display: none; }" in screen
    assert ".pm-views, .pm-swipe { display: none !important; }" in css
