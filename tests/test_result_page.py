"""v22: the result page puts the plan, the rebate offer and the Pass in order."""
import re
from pathlib import Path

from conftest import call
from test_api import sent  # noqa: F401  (sent is a fixture)

import api
import funnel
from common import table

WEB = Path(__file__).resolve().parents[1] / "web"


def test_every_element_the_design_page_script_uses_is_on_the_page():
    js = (WEB / "design.js").read_text()
    html = (WEB / "design.html").read_text()
    used = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)', js))
    have = re.findall(r'id="([^"]+)"', html)
    assert used - set(have) == set()
    assert len(have) == len(set(have)), "an id is used twice"


def test_the_result_page_reads_in_order():
    html = (WEB / "design.html").read_text()
    result = html[html.index('id="view-result"'):]
    order = [result.index(f'id="{i}"') for i in
             ("compare", "variant-btn", "more-btn", "estimate-card", "budget-line", "next-step", "rp-btn", "pro-btn",
              "quote-card", "plan-card", "rebate-offer", "plants", "design-details", "save-card", "home-card")]
    assert order == sorted(order)
    menu = result[result.index('id="more-list"'):result.index("</ul>", result.index('id="more-list"'))]
    for action in ("edit-btn", "share-toggle", "more-rename", "delete-open"):
        assert f'id="{action}"' in menu


def test_rebate_offer_events_are_counted_and_shown_in_admin(sent):  # noqa: F811
    for name in ("rebate_offer_seen", "rebate_offer_clicked"):
        assert call(api, "POST /api/event", {"name": name})["statusCode"] == 200
    totals = funnel.totals(table().scan()["Items"], 1)
    assert totals["rebate_offer_seen"] == 1 and totals["rebate_offer_clicked"] == 1
    from test_admin import call_admin
    _, summary = call_admin("GET /api/admin/summary")
    assert "rebate_offer_clicked" in [x["name"] for x in summary["funnel"]["extras"]]


def test_a_used_up_free_trial_offers_a_way_forward():
    js = (WEB / "design.js").read_text()
    assert '$("#variant-btn").hidden = trialUsed;' in js and '$("#fit-budget-btn").hidden = trialUsed;' in js
    assert '$("#save-jump").hidden = !trialUsed;' in js
