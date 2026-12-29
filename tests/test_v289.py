"""v28.9 (ADR-0054): what held up from a test of the whole site."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"


def page(name):
    return (WEB / name).read_text()


def test_pages_with_an_account_notice_a_sign_out_in_another_tab():
    for name in ("design.html", "plan.html", "home-plan.html"):
        assert page(name).count('src="/signout.js"') == 1
    assert "window.YVSignedOut(); window.location.href" in page("design.js")


def test_a_tab_reloads_once_and_only_after_a_sign_out():
    node = shutil.which("node")
    if not node:
        pytest.skip("needs node")
    run = """
var store = {}, on = {}, reloads = 0;
global.localStorage = { getItem: function (k) { return k in store ? store[k] : null; }, setItem: function (k, v) { store[k] = v; } };
global.sessionStorage = { removeItem: function () {} };
global.document = { hidden: false, addEventListener: function (n, f) { on[n] = f; } };
global.window = { addEventListener: function (n, f) { on[n] = f; }, location: { reload: function () { reloads += 1; } } };
%s
var seen = [];
on.visibilitychange(); on.pageshow(); seen.push(reloads);
store.yv_signed_out = "5"; on.storage({ key: "yv_signed_out" }); on.visibilitychange(); seen.push(reloads);
window.YVSignedOut(); on.visibilitychange(); seen.push(reloads);
console.log(JSON.stringify(seen));
""" % page("signout.js")
    assert json.loads(subprocess.run([node, "-e", run], capture_output=True, text=True, check=True).stdout) == [0, 1, 1]


def test_the_sample_plan_adds_up():
    plan = json.loads(page("examples/sample-plan.json"))
    ranges = [[int(x.replace(",", "")) for x in pair] for pair in re.findall(r"\$([\d,]+)\u2013\$([\d,]+)", plan["analysis"]["phasing"])]
    assert [sum(x) for x in zip(*ranges)] == [plan["estimate"]["low"], plan["estimate"]["high"]]
    assert "Each line is rounded" in page("plan.js")


def test_the_sample_yard_shows_only_real_prices():
    assert "countTo" not in page("demo.js") and "requestAnimationFrame" not in page("demo.js")      # v29.1: not even for half a second


def test_both_quote_forms_and_the_policy_say_what_is_shared():
    policy = re.search(r"Landscapers you pick.*", page("privacy.html")).group(0)
    for name in ("design.html", "home-plan.html"):
        said = re.search(r"Each landscaper gets:.*", page(name)).group(0)
        for thing in ("name", "email", "phone", "ZIP code", "timeline", "notes", "photo", "style", "size", "budget", "plants"):
            assert thing in said and thing in policy, (name, thing)


def test_nobody_is_offered_quotes_before_a_landscaper_has_joined():
    """The scripts put the usual words back once partners.json has a landscaper."""
    for name in ("design.html", "home-plan.html"):
        assert "Join the waitlist" in page(name) and not re.search(r"Get (free )?quotes|Request quotes", page(name))
    assert "Get free quotes" in page("design.js") and "Get quotes for the whole home" in page("home-plan.js")


def test_a_style_picked_on_the_sample_yard_is_named_above_the_photo():
    html = page("design.html")
    assert html.index('id="style-note"') < html.index('id="photo-tips"')
    assert "design starts here. Add a photo of your yard" in page("design.js")
