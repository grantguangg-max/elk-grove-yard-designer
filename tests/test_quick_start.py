"""v23: a first design is a photo, a style and a budget; everything else is under More choices."""
import re
from html.parser import HTMLParser
from pathlib import Path

from conftest import call
from test_api import sent  # noqa: F401  (sent is a fixture)

import api
import funnel
from common import table

WEB = Path(__file__).resolve().parents[1] / "web"
HTML = (WEB / "design.html").read_text()


def _form():
    start = HTML.index('<form id="design-form"')
    return HTML[start:HTML.index("</form>", start)]


def _block(html, start_marker, tag):
    """The element that starts at start_marker, up to its own closing tag."""
    start = html.index(start_marker)
    depth, i = 0, start
    pattern = re.compile(r"<(/?)%s[\s>]" % tag)
    for m in pattern.finditer(html, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return html[start:html.index(">", m.end() - 1) + 1]
        i = m.end()
    raise AssertionError("not closed")


def test_the_form_asks_for_style_and_budget_first():
    form = _form()
    order = [form.index(marker) for marker in
             ('id="area-summary"', 'name="style"', 'name="budget"', 'id="more-choices"', 'type="submit"')]
    assert order == sorted(order)
    more = _block(form, '<details class="fine-tune more-choices"', "details")
    for inside in ('name="sqft"', 'id="lawn-set"', 'id="keep-set"', 'id="route-set"', 'id="pick-plants"',
                   'name="uses"', 'name="sun"', 'name="notes"'):
        assert inside in more, inside
    for outside in ('name="style"', 'name="budget"', 'id="view-set"', 'id="match-box"', 'type="submit"'):
        assert outside not in more, outside
    assert '<details class="fine-tune more-choices" id="more-choices" open' not in form


def test_the_create_button_sits_in_the_choices_card():
    card = _block(_form(), '<div class="card step quick-card"', "div")
    assert 'class="quick-submit"' in card and 'type="submit"' in card


def test_photo_buttons_come_first_and_tips_are_folded():
    step = _block(HTML, '<div class="card step" id="step-photo"', "div")
    assert step.index('id="sample-btn"') < step.index('id="photo-tips"')
    assert '<details class="tips" id="photo-tips">' in step
    tips = _block(step, '<details class="tips" id="photo-tips"', "details")
    assert "landscapers" not in tips, "the photo-sharing line must stay visible"
    assert "landscapers" in step


def test_the_page_is_well_formed():
    class Check(HTMLParser):
        VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

        def __init__(self):
            super().__init__()
            self.stack = []

        def handle_starttag(self, tag, attrs):
            if tag not in self.VOID:
                self.stack.append(tag)

        def handle_endtag(self, tag):
            if tag in self.VOID:
                return
            assert self.stack and self.stack[-1] == tag, f"</{tag}> closes <{self.stack[-1] if self.stack else None}>"
            self.stack.pop()

    check = Check()
    check.feed(HTML)
    assert check.stack == []


def test_quick_start_events_are_counted(sent):  # noqa: F811
    for name in ("more_choices_opened", "plants_step_opened", "mark_step_opened"):
        assert call(api, "POST /api/event", {"name": name})["statusCode"] == 200
    totals = funnel.totals(table().scan()["Items"], 1)
    assert all(totals[n] == 1 for n in ("more_choices_opened", "plants_step_opened", "mark_step_opened"))


def test_a_new_photo_goes_straight_to_the_choices():
    js = (WEB / "design.js").read_text()
    checked = js[js.index("function checked(result)"):js.index("var PRIVACY_WORDS")]
    assert "openQuick(result)" in checked and "openPlants" not in checked
