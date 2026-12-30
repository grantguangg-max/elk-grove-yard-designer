"""ADR-0069: when Google refuses a drawing we keep its reason, retry within the page's 6 minutes, and tell Grant."""
import io
import json
import urllib.error

import boto3
import pytest

import gemini
import worker
from conftest import REGION
from test_worker import DESIGN_ID, design, item  # noqa: F401  (design is a fixture)

CAP = "Your project has exceeded its monthly spending cap."
BUSY = "Resource has been exhausted (e.g. check quota)."


def google_says(monkeypatch, code, body):
    def refuse(request, timeout):
        raise urllib.error.HTTPError("https://x", code, "no", {}, io.BytesIO(body))
    monkeypatch.setattr(gemini, "api_key", lambda: "k")
    monkeypatch.setattr(gemini.urllib.request, "urlopen", refuse)


def answer(message):
    return json.dumps({"error": {"code": 429, "message": message, "status": "RESOURCE_EXHAUSTED"}}).encode()


def test_googles_reason_is_kept(monkeypatch):
    google_says(monkeypatch, 429, answer(BUSY))
    with pytest.raises(gemini.GeminiTransient, match="HTTP 429: Resource has been exhausted"):
        gemini._post("m", {}, 5)


def test_an_answer_that_is_not_json_is_kept_too(monkeypatch):
    google_says(monkeypatch, 503, b"<html>\n  overloaded" + b"x" * 1000)
    with pytest.raises(gemini.GeminiTransient) as err:
        gemini._post("m", {}, 5)
    assert str(err.value).startswith("HTTP 503: <html> overloaded") and len(str(err.value)) <= 320


@pytest.mark.parametrize("message", [CAP, "The project spend cap was reached.", "Monthly spending limit exceeded"])
def test_our_own_spending_cap_is_not_worth_a_retry(monkeypatch, message):
    google_says(monkeypatch, 429, answer(message))
    with pytest.raises(gemini.GeminiError, match="HTTP 429"):
        gemini._post("m", {}, 5)


def deliver(attempt, handle):
    return worker.handler({"Records": [{"messageId": "m1", "receiptHandle": handle, "body": json.dumps({"id": DESIGN_ID}),
                                        "attributes": {"ApproximateReceiveCount": str(attempt)}}]}, None)


def test_the_retry_comes_soon_and_a_second_refusal_sends_the_alarm(design, monkeypatch, capsys):  # noqa: F811
    asked = []

    class Queue:
        def change_message_visibility(self, **kw):
            asked.append(kw)
    real = worker.client
    monkeypatch.setattr(worker, "client", lambda name, *a: Queue() if name == "sqs" else real(name, *a))
    design["calls"]["gemini_error"] = gemini.GeminiTransient("HTTP 429: " + BUSY)

    assert deliver(1, "h1") == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert [(a["ReceiptHandle"], a["VisibilityTimeout"]) for a in asked] == [("h1", worker.RETRY_SECONDS)]
    first = capsys.readouterr().out
    assert BUSY in first and '"gemini_error"' not in first      # one refusal that a retry may fix: no email

    assert deliver(2, "h2") == {"batchItemFailures": []}
    second = capsys.readouterr().out
    assert '"event": "gemini_error"' in second and BUSY in second
    assert len(asked) == 1 and item(design)["status"] == "failed"


def test_a_real_queue_accepts_the_shorter_wait(design):  # noqa: F811
    import os
    sqs, url = boto3.client("sqs", region_name=REGION), os.environ["QUEUE_URL"]
    sqs.send_message(QueueUrl=url, MessageBody=json.dumps({"id": DESIGN_ID}))
    handle = sqs.receive_message(QueueUrl=url)["Messages"][0]["ReceiptHandle"]
    design["calls"]["gemini_error"] = gemini.GeminiTransient("HTTP 503: busy")
    assert deliver(1, handle) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}


def test_a_busy_claude_does_not_send_the_gemini_alarm(design, monkeypatch, capsys):  # noqa: F811
    from botocore.exceptions import ClientError

    def throttled(*a, **k):
        raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "Converse")
    monkeypatch.setattr(gemini, "edit_image", throttled)
    deliver(2, "h")
    assert '"gemini_error"' not in capsys.readouterr().out
