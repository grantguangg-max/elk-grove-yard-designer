"""The privacy page says how emails to YardViz are handled."""
from pathlib import Path

PRIVACY = (Path(__file__).resolve().parents[1] / "web" / "privacy.html").read_text()


def test_the_policy_says_claude_helps_with_emails_and_a_person_approves():
    assert ("<strong>Emails you send us:</strong> we use Anthropic's Claude to help read and draft replies. "
            "A person approves every reply.") in PRIVACY
