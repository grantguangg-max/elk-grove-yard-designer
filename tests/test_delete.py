"""v21.2: homeowners delete designs they don't want."""
import json

import boto3
from conftest import BUCKET, REGION, call
from test_api import EMAIL, new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_sharing import _done
from test_views import area, design_with, home_of

import api
import funnel
import homes
from common import email_id, table


def body(r):
    return json.loads(r["body"])


def delete(cookies, design_id):
    return call(api, "DELETE /api/designs/{id}", cookies=cookies, path={"id": design_id})


def exists(key):
    try:
        boto3.client("s3", region_name=REGION).head_object(Bucket=BUCKET, Key=key)
        return True
    except Exception:  # noqa: BLE001
        return False


def test_delete_removes_the_design_its_images_and_its_place(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    first = body(new_design(cookies))["id"]
    _done(first)
    second = body(new_design(cookies))["id"]
    _done(second)
    homes.auto_pick(home_of(cookies)["id"], "front", first)
    table().update_item(Key={"pk": f"DESIGN#{first}"}, UpdateExpression="SET created_at = :t",
                        ExpressionAttributeValues={":t": 1})  # the older of the two
    r = delete(cookies, second)
    assert r["statusCode"] == 200 and body(r) == {"ok": True, "next": first, "new_pick": False}  # the pick stays
    assert "Item" not in table().get_item(Key={"pk": f"DESIGN#{second}"})
    assert not exists(f"designs/{second}.jpg") and not exists(f"designs/{second}-before.jpg")
    assert exists(f"designs/{first}.jpg")
    user = table().get_item(Key={"pk": email_id(EMAIL)})["Item"]
    assert second not in user["design_ids"] and first in user["design_ids"]
    me = body(call(api, "GET /api/me", cookies=cookies))
    assert [d["id"] for d in me["designs"]] == [first] and me["designs_left_today"] == 8  # not given back
    front = area(home_of(cookies), "front")
    assert front["versions"] == 1 and front["pick"]["id"] == first
    assert call(api, "GET /api/designs/{id}", cookies=cookies, path={"id": second})["statusCode"] == 400
    assert funnel.totals(table().scan()["Items"], 1)["design_deleted"] == 1


def test_deleting_the_pick_picks_the_newest_other_version(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    ids = [body(new_design(cookies))["id"] for _ in range(3)]
    for n, design_id in enumerate(ids):
        _done(design_id)
        table().update_item(Key={"pk": f"DESIGN#{design_id}"}, UpdateExpression="SET created_at = :t",
                            ExpressionAttributeValues={":t": 100 + n})
    homes.auto_pick(home_of(cookies)["id"], "front", ids[0])
    r = delete(cookies, ids[0])
    assert body(r)["next"] == ids[2] and body(r)["new_pick"] is True
    assert area(home_of(cookies), "front")["pick"]["id"] == ids[2]
    delete(cookies, ids[2])
    delete(cookies, ids[1])
    assert area(home_of(cookies), "front") is None  # nothing left: the area goes


def test_an_added_view_with_nothing_left_goes(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    first = body(new_design(cookies))["id"]
    _done(first)
    homes.auto_pick(home_of(cookies)["id"], "front", first)
    r, _ = design_with(cookies, view="new", viewLabel="Porch")
    porch = body(r)["id"]
    _done(porch)
    homes.auto_pick(home_of(cookies)["id"], "front", porch, "v2")
    assert [v["id"] for v in area(home_of(cookies), "front")["views"]] == ["v1", "v2"]
    assert body(delete(cookies, porch)) == {"ok": True, "next": None, "new_pick": False}
    front = area(home_of(cookies), "front")
    assert [v["id"] for v in front["views"]] == ["v1"] and front["pick"]["id"] == first


def test_what_cannot_be_deleted(sent, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_DESIGNS_PER_USER", "10")
    cookies = sign_in(sent)
    queued = body(new_design(cookies))["id"]
    r = delete(cookies, queued)
    assert r["statusCode"] == 400 and "wait until this design is finished" in body(r)["error"]
    quoted = body(new_design(cookies))["id"]
    _done(quoted)
    table().update_item(Key={"pk": f"DESIGN#{quoted}"}, UpdateExpression="SET quote_at = :t",
                        ExpressionAttributeValues={":t": 1})
    r = delete(cookies, quoted)
    assert r["statusCode"] == 400 and "Landscapers have this design" in body(r)["error"]
    in_home_quote = body(new_design(cookies))["id"]
    _done(in_home_quote)
    table().update_item(Key={"pk": f"HOME#{home_of(cookies)['id']}"}, UpdateExpression="SET quote = :q",
                        ExpressionAttributeValues={":q": {"designs": [in_home_quote]}})
    assert delete(cookies, in_home_quote)["statusCode"] == 400
    other = sign_in(sent, "someone@example.com")
    assert delete(other, in_home_quote)["statusCode"] == 400
    assert "Item" in table().get_item(Key={"pk": f"DESIGN#{in_home_quote}"})


def test_a_shared_design_takes_its_link_with_it(sent):  # noqa: F811
    cookies = sign_in(sent)
    design_id = body(new_design(cookies))["id"]
    _done(design_id)
    share = body(call(api, "POST /api/designs/{id}/share", {"confirm": True}, cookies=cookies, path={"id": design_id}))
    share_id = share["share"]["url"].rsplit("/", 1)[1]
    assert "Item" in table().get_item(Key={"pk": f"SHARE#{share_id}"})
    assert delete(cookies, design_id)["statusCode"] == 200
    assert "Item" not in table().get_item(Key={"pk": f"SHARE#{share_id}"})
    assert call(api, "GET /s/{id}", path={"id": share_id})["statusCode"] == 410  # gone


def test_a_guest_can_delete_a_trial_design(sent):  # noqa: F811
    from test_guests import body_of, done, guest_call, guest_design
    cookies, first = guest_design()
    design_id = body_of(first)["id"]
    done(design_id)
    r = guest_call("DELETE /api/designs/{id}", cookies=cookies, path={"id": design_id})
    assert r["statusCode"] == 200 and body(r)["next"] is None
    assert "Item" not in table().get_item(Key={"pk": f"DESIGN#{design_id}"})
