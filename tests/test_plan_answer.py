"""v20.1: a cut-off or unreadable plan answer gets one more try instead of failing the design."""
import json

import pytest
from test_worker import DESIGN_ID, PLAN, design, item, run  # noqa: F401  (fixtures)

import ai
import worker


class FakeBedrock:
    def __init__(self, text, stop="end_turn"):
        self.text, self.stop, self.calls = text, stop, []

    def converse(self, **kw):
        self.calls.append(kw)
        return {"output": {"message": {"content": [{"text": self.text}]}}, "stopReason": self.stop,
                "usage": {"outputTokens": 1999}}


def test_a_cut_off_answer_raises_truncated(monkeypatch, capsys):
    monkeypatch.setenv("TEXT_MODEL_REGION", "us-east-2")
    monkeypatch.setenv("TEXT_MODEL_ID", "m")
    fake = FakeBedrock('{"zones": [{"where": "a", "design": "b"}, {"where": "c"', stop="max_tokens")
    monkeypatch.setattr(ai, "client", lambda *a, **k: fake)
    with pytest.raises(ai.Truncated):
        ai.ask_json([], "s", "q", max_tokens=2000, label="plan")
    assert '"kind": "plan"' in capsys.readouterr().out and fake.calls[0]["inferenceConfig"]["maxTokens"] == 2000
    fake.text, fake.stop = '{"ok": true}', "end_turn"
    assert ai.ask_json([], "s", "q") == {"ok": True}


def plan_answers(design, monkeypatch, answers):
    """The planner answers in turn: an exception to raise, or a plan."""
    original = ai.ask_json
    seen = []

    def ask(images, system, question, **kw):
        if system == worker.PLAN_SYSTEM:
            seen.append((question, kw))
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return original(images, system, question, **kw)
    monkeypatch.setattr(ai, "ask_json", ask)
    return seen


def test_plan_retries_once_with_shorter_fields(design, monkeypatch):  # noqa: F811
    seen = plan_answers(design, monkeypatch, [json.JSONDecodeError("Expecting ',' delimiter", "x", 6251), dict(PLAN)])
    run()
    assert item(design)["status"] == "done"
    assert len(seen) == 2 and worker.PLAN_SHORTER in seen[1][0] and worker.PLAN_SHORTER not in seen[0][0]
    assert seen[0][1]["max_tokens"] == worker.PLAN_TOKENS and "compact JSON" in seen[0][0]


def test_two_bad_plan_answers_fail_the_design(design, monkeypatch):  # noqa: F811
    plan_answers(design, monkeypatch, [ai.Truncated("cut"), ai.Truncated("cut again")])
    run()
    d = item(design)
    assert d["status"] == "failed" and "Something went wrong" in d["message"]
