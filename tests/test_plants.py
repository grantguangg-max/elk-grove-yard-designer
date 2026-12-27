"""v19 (ADR-0019): choose your own plants."""
import io
import json
import sys
from pathlib import Path

import pytest
from conftest import BUCKET, call
from PIL import Image
from test_admin import call_admin
from test_api import _finish, new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_worker import DESIGN_ID, design, item, run  # noqa: F401  (fixtures)

import ai
import api
import gemini
import plan
import plants
import worker
from common import now, table

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_plants  # noqa: E402


# ---------- the checked list ----------

def test_the_list_is_complete_and_consistent():
    plist = plants.catalog()
    assert len(plist) >= 250
    assert len({p["id"] for p in plist}) == len(plist)
    for p in plist:
        assert p["water"] in ("VL", "LO", "M", "H", "U", "NR", "NA"), p["name"]
        assert p["pet"] in ("S", "T", "?") and p["invasive"] in ("", "high", "moderate", "limited", "watch"), p["name"]
        assert p["type"] in ("tree", "shrub", "perennial", "grass", "groundcover", "succulent", "vine", "annual",
                             "lawn"), p["name"]
        assert p["sun"] in plants.SUN_LABELS and p["leaf"] in ("E", "D", "DS", "WD", "SD", "A", "AW", "LC", "LW")
        assert p["height"] > 0 and p["foliage"]
        for span in (p["bloom"], p["extra"]):
            assert span is None or (1 <= span["from"] <= 12 and 1 <= span["to"] <= 12)
        assert p["wucols"], p["name"]  # every rating says where it came from
        if p["group"] == "W":
            assert plants.rebate_ok(p), p["name"]  # "water-wise" only when WUCOLS says very low or low


def test_checked_facts_from_the_sources():
    by = plants.by_id()
    # WUCOLS Region 2, not what we expected: these are moderate in the Central Valley.
    assert by["pacific-mist-manzanita"]["water"] == "M" and by["breeze-dwarf-mat-rush"]["water"] == "M"
    assert by["toyon"]["water"] == "VL" and by["deer-grass"]["water"] == "LO"
    assert by["leyland-cypress"]["water"] == "NA"
    # Cal-IPC and ASPCA.
    assert by["fig"]["invasive"] == "moderate" and by["mexican-feather-grass"]["invasive"] == "limited"
    assert by["grosso-lavender"]["pet"] == "T" and by["coral-bells"]["pet"] == "S" and by["lilac"]["pet"] == "?"


def test_web_copy_is_in_step_with_the_list():
    assert (ROOT / "web" / "plants.json").read_text(encoding="utf-8") == build_plants.build(), \
        "Run python3 scripts/build_plants.py"


def test_find_by_name_nickname_botanical_and_typo():
    assert plants.find("Cleveland sage")["id"] == "cleveland-sage"
    assert plants.find("cleavland sage")["id"] == "cleveland-sage"
    assert plants.find("Salvia clevelandii")["id"] == "cleveland-sage"
    assert plants.find("crepe myrtle")["id"] == "crape-myrtle"
    assert plants.find("deergrass")["id"] == "deer-grass"
    assert plants.find("zzz qqq") is None and plants.find("") is None


def test_season_lines_name_the_main_change():
    by = plants.by_id()
    assert "BARE branches" in plants.season_line(by["western-redbud"], "winter")
    assert "magenta" in plants.season_line(by["western-redbud"], "spring")
    assert "DRIED UP" in plants.season_line(by["california-poppy"], "summer")
    assert "TAN, DORMANT" in plants.season_line(by["bermuda-grass-lawn"], "winter")
    assert "unchanged" in plants.season_line(by["tall-fescue-lawn"], "winter")
    winter_lavender = plants.season_line(by["grosso-lavender"], "winter")
    assert "NO flowers" in winter_lavender and "purple" not in winter_lavender
    assert "red berries" in plants.season_line(by["toyon"], "winter")


def test_warnings_for_this_yard():
    by = plants.by_id()
    w = plants.warnings(by["japanese-maple"], {"sun": "full_sun"})
    assert any("rebate" in x for x in w) and any("full sun" in x for x in w)
    assert any("ASPCA" in x for x in plants.warnings(by["grosso-lavender"], {"uses": ["pets"]}))
    assert plants.warnings(by["grosso-lavender"], {}) == []
    assert any("Central Valley" in x for x in plants.warnings(by["leyland-cypress"]))
    assert any("Invasive Plant Council" in x for x in plants.warnings(by["pampas-grass"]))


def test_look_reads_well():
    text = plants.look(plants.by_id()["california-fuchsia"])
    assert text.startswith("California fuchsia (Epilobium canum): perennial") and "scarlet trumpets" in text
    assert "flowers flowers" not in text and "trumpets flowers" not in text


# ---------- typed-in plants ----------

BOTTLE_TREE = {"recognized": True, "name": "Bottle tree", "botanical": "Brachychiton populneus", "type": "tree",
               "sun": "sun", "height_ft": 30, "width_ft": 20, "leaf": "E", "foliage": "glossy poplar-like",
               "bloom": "5-6 cream bells", "fall": "-", "water": "LO", "pet_toxic": "unsure", "invasive": "no",
               "note": "Tough in heat."}


def test_check_typed_marks_ai_facts_and_never_trusts_its_water_rating():
    p = plants.check_typed("bottle tree", lambda *a, **k: dict(BOTTLE_TREE))
    assert p["source"] == "ai" and p["id"] == "x-brachychiton-populneus"
    assert p["water"] == "U" and p["water_ai"] == "LO" and not plants.rebate_ok(p)
    shown = plants.typed_public(p)
    assert shown["tags"][0] == "Low water (AI estimate)" and "Rebate OK" not in shown["tags"]
    assert any("AI" in w for w in plants.warnings(p))
    assert plants.check_typed("asdf", lambda *a, **k: {"recognized": False}) is None
    listed = plants.check_typed("cleveland", lambda *a, **k: {**BOTTLE_TREE, "name": "Cleveland sage",
                                                                "botanical": "Salvia clevelandii"})
    assert listed["source"] == "list" and listed["id"] == "cleveland-sage"


@pytest.fixture
def pass_user(sent, monkeypatch):  # noqa: F811
    cookies = sign_in(sent)
    user_pk = api._session_user({"cookies": cookies})["pk"]
    table().update_item(Key={"pk": user_pk}, UpdateExpression="SET pass_until = :t",
                        ExpressionAttributeValues={":t": now() + 30 * 86400})
    monkeypatch.setenv("PASS_DESIGNS_PER_DAY", "10")
    asked = []

    def fake_ask(images, system, question, **kw):
        asked.append(question)
        return dict(BOTTLE_TREE)
    monkeypatch.setattr(ai, "ask_json", fake_ask)
    return {"cookies": cookies, "asked": asked, "user": user_pk}


def body(response):
    return json.loads(response["body"])


def test_plant_check_is_for_pass_holders(sent):  # noqa: F811
    cookies = sign_in(sent)
    r = call(api, "POST /api/plants/check", {"name": "bottle tree"}, cookies=cookies)
    assert r["statusCode"] == 400 and "Project Pass" in body(r)["error"]


def test_listed_plants_cost_nothing_and_typed_ones_are_asked_once(pass_user):
    cookies, asked = pass_user["cookies"], pass_user["asked"]
    r = body(call(api, "POST /api/plants/check", {"name": "cleavland sage"}, cookies=cookies))
    assert r["listed"] and r["plant"]["id"] == "cleveland-sage" and not asked
    r = body(call(api, "POST /api/plants/check", {"name": "bottle tree"}, cookies=cookies))
    assert not r["listed"] and r["plant"]["id"] == "x-brachychiton-populneus" and len(asked) == 1
    saved = table().get_item(Key={"pk": "PLANT#x-brachychiton-populneus"})["Item"]
    assert saved["status"] == "pending" and saved["query"] == "bottle tree"
    again = body(call(api, "POST /api/plants/check", {"name": "Bottle  Tree"}, cookies=cookies))
    assert again["plant"]["id"] == "x-brachychiton-populneus" and len(asked) == 1  # saved answer
    bad = call(api, "POST /api/plants/check", {"name": "<script>"}, cookies=cookies)
    assert bad["statusCode"] == 400


def test_plant_lookups_have_a_daily_limit(pass_user, monkeypatch):
    monkeypatch.setenv("DAILY_PLANT_CHECKS_PER_USER", "2")
    cookies = pass_user["cookies"]
    for name in ("plant one", "plant two"):
        assert call(api, "POST /api/plants/check", {"name": name}, cookies=cookies)["statusCode"] == 200
    r = call(api, "POST /api/plants/check", {"name": "plant three"}, cookies=cookies)
    assert r["statusCode"] == 400 and "today" in body(r)["error"]


def test_admin_approval_feeds_the_picker(pass_user):
    cookies = pass_user["cookies"]
    call(api, "POST /api/plants/check", {"name": "bottle tree"}, cookies=cookies)
    assert body(call(api, "GET /api/plants/extra", cookies=cookies))["plants"] == []
    status, rows = call_admin("GET /api/admin/plants")
    assert status == 200 and rows["plants"][0]["status"] == "pending"
    status, out = call_admin("POST /api/admin/plants", {"id": "x-brachychiton-populneus", "action": "approve"})
    assert status == 200 and out["approved"] == 1
    extra = body(call(api, "GET /api/plants/extra", cookies=cookies))["plants"]
    assert [p["id"] for p in extra] == ["x-brachychiton-populneus"]
    call_admin("POST /api/admin/plants", {"id": "x-brachychiton-populneus", "action": "reject"})
    assert body(call(api, "GET /api/plants/extra", cookies=cookies))["plants"] == []
    assert api._typed_plant("x-brachychiton-populneus") is None


# ---------- choosing plants for a design ----------

def test_choosing_plants_needs_the_pass(sent):  # noqa: F811
    cookies = sign_in(sent)
    r = new_design(cookies, plants=["cleveland-sage"])
    assert r["statusCode"] == 400 and "Project Pass" in body(r)["error"]


def test_chosen_plants_are_saved_with_their_facts(pass_user):
    cookies = pass_user["cookies"]
    call(api, "POST /api/plants/check", {"name": "bottle tree"}, cookies=cookies)
    r = new_design(cookies, plants=["cleveland-sage", "japanese-maple", "x-brachychiton-populneus"])
    assert r["statusCode"] == 200
    d = body(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": body(r)["id"]}))
    chosen = {c["id"]: c for c in d["chosen_plants"]}
    assert list(chosen) == ["cleveland-sage", "japanese-maple", "x-brachychiton-populneus"]
    assert chosen["cleveland-sage"]["water"] == "LO" and chosen["japanese-maple"]["warnings"]
    saved = table().get_item(Key={"pk": f"DESIGN#{d['id']}"})["Item"]["prefs"]["plants"]
    assert saved[0]["look"].startswith("Cleveland sage (Salvia clevelandii)")
    assert saved[2]["source"] == "ai"
    assert "plants" not in table().get_item(Key={"pk": pass_user["user"]})["Item"]["last_prefs"]


@pytest.mark.parametrize("chosen", [["no-such-plant"], ["x-never-checked"], [f"p{i}" for i in range(9)], "sage"])
def test_bad_plant_choices_are_refused(pass_user, chosen):
    r = new_design(pass_user["cookies"], plants=chosen)
    assert r["statusCode"] == 400


# ---------- swapping and adding on a finished design ----------

def finished_with_plants(cookies):
    design_id = body(new_design(cookies))["id"]
    _finish(design_id)
    table().update_item(Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET analysis = :a",
                        ExpressionAttributeValues={":a": {"design_summary": "Poppies along the walk.", "zones": [],
                                                          "plants": [{"name": "California poppy", "water": "very low"},
                                                                     {"name": "Deer grass", "water": "low"}]}})
    return design_id


def test_swap_and_add_make_an_edit_of_the_design(pass_user):
    cookies = pass_user["cookies"]
    design_id = finished_with_plants(cookies)
    r = call(api, "POST /api/designs/{id}/plants",
             {"swap": [{"from": "california poppy", "to": "hummingbird-sage"}], "add": ["toyon"]},
             cookies=cookies, path={"id": design_id})
    assert r["statusCode"] == 200
    new_id = body(r)["id"]
    saved = table().get_item(Key={"pk": f"DESIGN#{new_id}"})["Item"]
    assert saved["edit_of"] == design_id and saved["variant_of"] == design_id
    assert saved["plant_swaps"][0]["from"] == "California poppy"
    assert saved["plant_swaps"][0]["to"]["id"] == "hummingbird-sage" and saved["plant_adds"][0]["id"] == "toyon"
    assert [c["id"] for c in saved["prefs"]["plants"]] == ["hummingbird-sage", "toyon"]
    shown = body(call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": new_id}))
    assert shown["plant_changes"] == ["California poppy → Hummingbird sage", "Added Toyon"]


@pytest.mark.parametrize("change", [
    {},
    {"swap": [{"from": "Oak tree", "to": "toyon"}]},
    {"swap": [{"from": "Deer grass", "to": "no-such-plant"}]},
    {"swap": [{"from": "Deer grass", "to": "toyon"}, {"from": "deer grass", "to": "toyon"}]},
    {"add": ["toyon"] * 5},
])
def test_bad_plant_changes_are_refused(pass_user, change):
    design_id = finished_with_plants(pass_user["cookies"])
    r = call(api, "POST /api/designs/{id}/plants", change, cookies=pass_user["cookies"], path={"id": design_id})
    assert r["statusCode"] == 400


def test_changing_plants_needs_the_pass(sent):  # noqa: F811
    cookies = sign_in(sent)
    design_id = body(new_design(cookies))["id"]
    _finish(design_id)
    r = call(api, "POST /api/designs/{id}/plants", {"add": ["toyon"]}, cookies=cookies, path={"id": design_id})
    assert r["statusCode"] == 400 and "Project Pass" in body(r)["error"]


# ---------- the worker ----------

def chosen(*ids):
    return [plants.snapshot(plants.by_id()[i]) for i in ids]


def test_chosen_plants_go_into_the_plan_and_the_brief(design):  # noqa: F811
    prefs = item(design)["prefs"]
    prefs["plants"] = chosen("western-redbud", "grosso-lavender")
    design["table"].update_item(Key={"pk": f"DESIGN#{DESIGN_ID}"}, UpdateExpression="SET prefs = :p",
                                ExpressionAttributeValues={":p": prefs})
    run()
    plan_q = design["calls"]["plan"]
    assert "chose these plants and wants every one" in plan_q and "Western redbud (Cercis occidentalis)" in plan_q
    brief = design["calls"]["renders"][0]["instruction"]
    assert "homeowner's own plant choices" in brief and "Grosso lavender (Lavandula x intermedia 'Grosso')" in brief
    names = [p["name"] for p in item(design)["analysis"]["plants"]]
    # The planner left them out: they're added, first, marked as the homeowner's.
    assert names[:2] == ["Western redbud", "Grosso lavender"]
    assert all(p.get("chosen") for p in item(design)["analysis"]["plants"][:2])


def test_water_use_comes_from_the_checked_list():
    out = worker.public_plan({"plants": [{"name": "Japanese maple", "water": "low"},
                                         {"name": "Mystery shrub", "water": "low"}]},
                             {"avoid": [], "uses": []})
    by = {p["name"]: p for p in out["plants"]}
    assert by["Japanese maple"]["water"] == "moderate" and by["Japanese maple"]["water_source"] == "WUCOLS"
    assert by["Mystery shrub"]["water"] == "low" and "water_source" not in by["Mystery shrub"]


def test_a_chosen_pet_toxic_plant_is_kept_but_others_are_dropped():
    prefs = {"avoid": ["pet_toxic"], "uses": [], "plants": chosen("grosso-lavender")}
    out = worker.public_plan({"plants": [{"name": "Grosso lavender"}, {"name": "Oleander"}]}, prefs)
    assert [p["name"] for p in out["plants"]] == ["Grosso lavender"]


def test_rebate_counts_only_very_low_and_low_water():
    design_item = {"prefs": {"sqft": 600, "area": "front", "lawn": "replace_all", "features": []},
                   "analysis": {"plants": [{"name": "A", "water": "low"}, {"name": "B", "water": "high"},
                                           {"name": "C", "water": "not rated"}]}}
    shop = {"plants": [{"name": n, "quantity": 5, "mature_width_ft": 3} for n in ("A", "B", "C")]}
    rows = {r["name"]: r["eligible"] for r in plan.rebate(design_item, shop)["worksheet"]}
    assert rows == {"A": True, "B": False, "C": False}


EDIT_ID = "b" * 32


def jpeg(color, size=(1024, 768)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


def test_plant_edit_changes_only_the_marked_area_of_the_finished_design(design):  # noqa: F811
    s3 = design["s3"]
    s3.put_object(Bucket=BUCKET, Key="designs/prev-before.jpg", Body=jpeg((120, 120, 120)))
    s3.put_object(Bucket=BUCKET, Key="designs/prev.jpg", Body=jpeg((30, 160, 60)))
    mask = Image.new("L", (1024, 768), 0)
    mask.paste(255, (0, 500, 1024, 768))
    buffer = io.BytesIO()
    mask.save(buffer, "PNG")
    s3.put_object(Bucket=BUCKET, Key="clean/masks/prev.png", Body=buffer.getvalue())
    prefs = item(design)["prefs"]
    design["table"].update_item(
        Key={"pk": f"DESIGN#{DESIGN_ID}"},
        UpdateExpression="SET #s = :d, before_key = :b, design_key = :k, mask_key = :m, analysis = :a, estimate = :e",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":d": "done", ":b": "designs/prev-before.jpg", ":k": "designs/prev.jpg",
                                   ":m": "clean/masks/prev.png", ":e": {"low": 1, "high": 2},
                                   ":a": {"design_summary": "California poppy drifts along the walk.",
                                          "zones": [{"where": "front strip", "design": "12 california poppy"}],
                                          "plants": [{"name": "California poppy", "water": "very low"},
                                                     {"name": "Deer grass", "water": "low"}]}})
    swap = {"from": "California poppy", "to": chosen("hummingbird-sage")[0]}
    design["table"].put_item(Item={
        "pk": f"DESIGN#{EDIT_ID}", "owner": "u", "status": "queued", "photo_id": "p", "clean_key": "clean/p.jpg",
        "prefs": {**prefs, "plants": [swap["to"]]}, "created_at": 2, "edit_of": DESIGN_ID,
        "plant_swaps": [swap], "plant_adds": chosen("toyon")})
    sent_images = []
    original_edit = gemini.edit_image

    def spy(photo, instruction, extra_images=()):
        sent_images.append(photo)
        return original_edit(photo, instruction, extra_images)
    gemini.edit_image = spy
    try:
        worker.process(EDIT_ID)
    finally:
        gemini.edit_image = original_edit
    done = design["table"].get_item(Key={"pk": f"DESIGN#{EDIT_ID}"})["Item"]
    assert done["status"] == "done" and done["quality"]["edit"] is True
    assert sent_images[0] == s3.get_object(Bucket=BUCKET, Key="designs/prev.jpg")["Body"].read()
    brief = design["calls"]["renders"][0]["instruction"]
    assert "Replace every California poppy with Hummingbird sage (Salvia spathacea)" in brief
    assert "Add a drift of 3 to 7 Toyon" in brief and "every plant not named above" in brief
    result = Image.open(io.BytesIO(s3.get_object(Bucket=BUCKET, Key=done["design_key"])["Body"].read())).convert("RGB")
    top, bottom = result.getpixel((512, 100)), result.getpixel((512, 700))
    assert abs(top[1] - 160) < 12 and abs(top[0] - 30) < 12        # outside the area: the finished design
    assert bottom[0] > 150 or bottom[2] > 150                      # inside: Gemini's change
    names = [p["name"] for p in done["analysis"]["plants"]]
    assert names[:2] == ["Hummingbird sage", "Toyon"] and "California poppy" not in names
    assert "Hummingbird sage" in done["analysis"]["design_summary"]
    assert done["analysis"]["zones"][0]["design"] == "12 Hummingbird sage"
    assert done["estimate"] == {"low": 1, "high": 2}


def test_edit_of_an_expired_design_is_a_friendly_rejection(design):  # noqa: F811
    prefs = item(design)["prefs"]
    design["table"].put_item(Item={
        "pk": f"DESIGN#{EDIT_ID}", "owner": "u", "status": "queued", "photo_id": "p", "clean_key": "clean/p.jpg",
        "prefs": prefs, "created_at": 2, "edit_of": "c" * 32, "plant_swaps": [], "plant_adds": chosen("toyon")})
    worker.process(EDIT_ID)
    done = design["table"].get_item(Key={"pk": f"DESIGN#{EDIT_ID}"})["Item"]
    assert done["status"] == "rejected" and "expired" in done["message"]


def test_changed_area_finds_what_the_design_changed():
    import area
    before = Image.new("RGB", (400, 300), (120, 120, 120))
    after = before.copy()
    after.paste((20, 60, 20), (0, 200, 400, 300))  # darker: the mask compares brightness
    mask = area.changed_area(before, after)
    assert mask.getpixel((200, 250)) == 255 and mask.getpixel((200, 50)) == 0
    assert area.changed_area(before, before.copy()) is None


def test_a_chosen_plant_named_differently_by_the_planner_is_listed_once():
    typed = {"id": "x-malus-domestica", "name": "Apple Tree", "botanical": "Malus domestica", "look": "", "water": "U",
             "source": "ai"}
    prefs = {"avoid": [], "uses": [], "plants": [typed] + chosen("cleveland-sage")}
    out = worker.public_plan({"plants": [{"name": "Apple Tree (Malus domestica)", "water": "moderate"},
                                         {"name": "Cleveland Sage", "water": "low"},
                                         {"name": "Salvia clevelandii 'Allen Chickering'", "water": "low"},
                                         {"name": "Deer grass", "water": "low"}]}, prefs)
    names = [p["name"] for p in out["plants"]]
    assert names == ["Apple Tree", "Cleveland sage", "Deer grass"]
    assert out["plants"][0]["chosen"] and out["plants"][0]["water"] == "moderate"
