"""v30.3 (ADR-0062): the planting map is easy to find, and a plan without one says why."""
import plan
from test_v297 import WEB, needs_node, node


def test_the_design_page_and_the_plan_link_to_the_map():
    design, page, script = ((WEB / f).read_text() for f in ("design.js", "design.html", "plan.js"))
    assert '"/plan.html#d=" + d.id + "&map"' in design and 'id="rp-map"' in page
    assert "(&map)?" in script and 'id="pl-to-map"' in (WEB / "plan.html").read_text()
    assert 'id="pl-map" hidden' not in (WEB / "plan.html").read_text()


@needs_node
def test_a_plan_without_a_map_says_why():
    got = node("""var L = { plants: [{ name: "Sage" }] };
console.log(JSON.stringify([{ prefs: { area: "front" }, shopping: L }, { prefs: { area: "back" }, shopping: L }, { prefs: {}, shopping: L }, { prefs: { area: "front" }, shopping: { plants: [] } }, { prefs: { area: "other", photo_area: "front" }, shopping: L }, { prefs: { area: "other", photo_area: "back" }, shopping: L }].map(M.missing)));""")
    assert got[0] == "" and "front yards" in got[1] and "front yards" in got[2] and "no new plants" in got[3] and got[4] == "" and "front yards" in got[5]


def test_a_front_yard_with_its_own_name_is_a_front_yard():
    assert plan.is_front({"area": "front"}) and plan.is_front({"area": "other", "photo_area": "front"})
    assert not plan.is_front({"area": "other"}) and not plan.is_front({"area": "back"}) and not plan.is_front({})


def test_the_top_bar_does_not_cover_the_maps_heading():
    assert "#pl-map { scroll-margin-top: 92px; }" in (WEB / "styles.css").read_text()
