"""Choosing the Project Pass, then signing in, goes on to checkout (ADR-0012 addendum)."""
import re
from pathlib import Path

from test_api import EMAIL, sent  # noqa: F401  (sent is a fixture)
from test_guests import done, body_of, guest_call, guest_design

from common import email_id, table

WEB = Path(__file__).resolve().parents[1] / "web"


def open_link(sent):  # noqa: F811
    link = sent["links"][-1][1]
    query = dict(p.split("=", 1) for p in link.split("?", 1)[1].split("&"))
    return guest_call("GET /api/auth/verify", query=query)


def ask(cookies=None, **extra):
    response = guest_call("POST /api/auth/start", {"email": EMAIL, "agree": True, **extra}, cookies=cookies)
    assert response["statusCode"] == 200, response["body"]


def account():
    return table().get_item(Key={"pk": email_id(EMAIL)})["Item"]


def test_buying_from_the_home_page_goes_to_checkout(sent):  # noqa: F811
    ask(next="pass")
    assert open_link(sent)["headers"]["Location"] == "/design.html#pass"
    assert "login_next" not in account()


def test_buying_from_a_trial_design_saves_it_and_goes_to_checkout(sent):  # noqa: F811
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    done(design_id)
    ask(cookies, next="pass")
    response = open_link(sent)
    assert response["headers"]["Location"] == f"/design.html#pass={design_id}"
    assert table().get_item(Key={"pk": f"DESIGN#{design_id}"})["Item"]["owner"] == email_id(EMAIL)


def test_only_the_pass_is_accepted_as_a_next_step(sent):  # noqa: F811
    ask(next="https://example.com")
    assert "login_next" not in account()
    assert open_link(sent)["headers"]["Location"] == "/design.html"


def test_choosing_the_pass_moments_after_asking_for_a_link(sent):  # noqa: F811
    ask()
    ask(next="pass")
    assert len(sent["links"]) == 1  # no second email within a minute
    assert open_link(sent)["headers"]["Location"] == "/design.html#pass"
    # The link is used, so asking again so soon has nothing to point at checkout.
    ask(next="pass")
    assert "login_next" not in account()


def test_a_later_plain_sign_in_does_not_open_checkout(sent):  # noqa: F811
    ask(next="pass")
    table().update_item(Key={"pk": email_id(EMAIL)}, UpdateExpression="SET sent_at = :z",
                        ExpressionAttributeValues={":z": 0})
    ask()
    assert open_link(sent)["headers"]["Location"] == "/design.html"


def test_the_pass_card_has_an_email_box_for_visitors():
    html = (WEB / "design.html").read_text()
    card = html[html.index('id="ns-diy"'):html.index('id="ns-pro"')]
    assert 'id="rp-form"' in card and re.search(r'<form class="rp-form"[^>]* hidden>', card)
    assert "opens checkout" in card
