"""Help chat: answers, account facts, server-side history, limits, handoff, admin view (ADR-0015)."""
import json

import pytest
from conftest import call
from test_api import new_design, sent, sign_in  # noqa: F401  (sent is a fixture)
from test_admin import call_admin

import api
import chat
import emails

CONV = "conv_abcdefghijklmnop"


@pytest.fixture
def model(sent, monkeypatch):
    box = {"calls": [], "answer": "You can make 3 free designs a day.", "mail": []}

    def fake(system, messages):
        box["calls"].append((system, messages))
        if isinstance(box["answer"], Exception):
            raise box["answer"]
        return box["answer"]
    monkeypatch.setattr(chat, "ask_model", fake)
    monkeypatch.setattr(emails, "send_simple", lambda to, subject, text, html, reply_to=None: box["mail"].append((to, subject, text, reply_to)))
    return box


def ask(text, cookies=None, conv=CONV, ip="203.0.113.7"):
    event_body = {"conversationId": conv, "message": text, "page": "/"}
    response = api.handler({"routeKey": "POST /api/chat", "body": json.dumps(event_body),
                            "headers": {"x-forwarded-for": f"{ip}, 130.176.1.1"}, "cookies": cookies or []}, None)
    return response["statusCode"], json.loads(response["body"])


def test_visitor_gets_an_answer_without_account_facts(model):
    status, body = ask("How many free designs do I get?")
    assert status == 200 and body == {"reply": "You can make 3 free designs a day.", "handoff": False, "signedIn": False}
    system, messages = model["calls"][0]
    assert "not signed in" in system and "Project Pass: $29" in system
    assert messages == [{"role": "user", "text": "How many free designs do I get?"}]


def test_signed_in_homeowner_gets_their_own_facts(model, sent):
    cookies = sign_in(sent)
    new_design(cookies)
    status, body = ask("Is my pass active?", cookies=cookies)
    assert status == 200 and body["signedIn"] is True
    system = model["calls"][-1][0]
    assert "Signed in as owner@example.com" in system and "Project Pass: none" in system
    assert "Designs today: 1 of 3 used" in system and "Design: Front yard" in system


def test_history_is_kept_on_the_server(model):
    ask("Hi")
    model["answer"] = "Sure."
    ask("And the Pass?")
    messages = model["calls"][-1][1]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[1]["text"] == "You can make 3 free designs a day."


def test_handoff_marker_is_stripped_and_flagged(model):
    model["answer"] = "Grant handles refunds; I can pass this on.\n[[HANDOFF]]"
    status, body = ask("I want a refund")
    assert body["handoff"] is True and "[[HANDOFF]]" not in body["reply"]


def test_model_failure_gives_a_polite_fallback(model):
    model["answer"] = RuntimeError("bedrock down")
    status, body = ask("Hello?")
    assert status == 200 and body["handoff"] is True and "grant@yardviz.com" in body["reply"]


def test_limits_and_bad_input(model, monkeypatch):
    assert ask("x" * 801)[0] == 400
    assert ask("   ")[0] == 400
    assert ask("hi", conv="short")[0] == 400
    monkeypatch.setenv("CHAT_PER_IP", "2")
    assert ask("one", ip="198.51.100.1")[0] == 200
    assert ask("two", ip="198.51.100.1", conv="conv_second_conversation")[0] == 200
    status, body = ask("three", ip="198.51.100.1", conv="conv_third_conversation1")
    assert status == 400 and "a lot of questions" in body["error"]
    monkeypatch.setenv("CHAT_DAILY_TOTAL", "3")
    status, body = ask("four", ip="198.51.100.9")
    assert status == 400 and "resting" in body["error"]


def test_handoff_emails_grant_with_the_conversation(model):
    ask("My pass isn't working")
    bad = call(api, "POST /api/chat/handoff", {"conversationId": CONV, "message": "help"})
    assert bad["statusCode"] == 400  # a visitor must give an email
    ok = call(api, "POST /api/chat/handoff", {"conversationId": CONV, "email": "ana@example.com", "message": "Paid but no pass"})
    assert ok["statusCode"] == 200
    to, subject, text, reply_to = model["mail"][-1]
    assert to == "grant@yardviz.com" and reply_to == "ana@example.com"
    assert "Paid but no pass" in text and "My pass isn't working" in text
    call(api, "POST /api/chat/handoff", {"conversationId": CONV, "email": "ana@example.com", "message": "again"})
    third = call(api, "POST /api/chat/handoff", {"conversationId": CONV, "email": "ana@example.com", "message": "again"})
    assert third["statusCode"] == 400 and len(model["mail"]) == 2


def test_admin_sees_recent_chats(model):
    ask("Do I qualify for the rebate?")
    status, body = call_admin("GET /api/admin/chats")
    assert status == 200 and body["chats"][0]["turns"][0]["text"] == "Do I qualify for the rebate?"
    assert body["chats"][0]["signed_in"] is False
