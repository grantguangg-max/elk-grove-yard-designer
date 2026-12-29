"""v29.9 (ADR-0062): on a phone the planting map opens on the plants, not on the driveway."""
from test_v297 import needs_node, node


@needs_node
def test_a_narrow_screen_opens_where_most_plants_are():
    got = node("""
var right = [300, 340, 400, 460, 520, 590], left = [20, 60, 90, 120, 600];
console.log(JSON.stringify([M.start(right, 340, 620), M.start(left, 340, 620), M.start([], 340, 620), M.start([610], 340, 620)]));""")
    assert 250 < got[0] <= 280      # the driveway on the left is out of view
    assert got[1] == 0              # a driveway on the right: stay at the left edge
    assert got[2] == 0 and got[3] == 280      # never past the end
