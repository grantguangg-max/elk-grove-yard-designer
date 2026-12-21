"""All outgoing email goes through SES v2 from one sender address."""
import os
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from common import client, esc


def sender():
    return os.environ["SENDER_EMAIL"]


def site():
    return os.environ["SITE_URL"].rstrip("/")


def send_simple(to, subject, text, html, reply_to=None):
    kwargs = {}
    if reply_to:
        kwargs["ReplyToAddresses"] = [reply_to]
    client("sesv2").send_email(
        FromEmailAddress=formataddr(("YardViz", sender())),
        Destination={"ToAddresses": [to]},
        Content={
            "Simple": {
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": text}, "Html": {"Data": html}},
            }
        },
        **kwargs,
    )


def send_with_attachments(to, subject, text, html, attachments, reply_to=None):
    """attachments: list of (filename, bytes, mime subtype such as 'jpeg')."""
    message = MIMEMultipart("mixed")
    message["Subject"] = subject
    message["From"] = formataddr(("YardViz", sender()))
    message["To"] = to
    if reply_to:
        message["Reply-To"] = reply_to
    body = MIMEMultipart("alternative")
    body.attach(MIMEText(text, "plain", "utf-8"))
    body.attach(MIMEText(html, "html", "utf-8"))
    message.attach(body)
    for filename, data, subtype in attachments:
        part = MIMEApplication(data, _subtype=subtype)
        part.add_header("Content-Disposition", "attachment", filename=filename)
        message.attach(part)
    client("sesv2").send_email(
        FromEmailAddress=sender(),
        Destination={"ToAddresses": [to]},
        Content={"Raw": {"Data": message.as_bytes()}},
    )


def sign_in_link(email, link):
    text = (
        "Hi,\n\nHere's your link to sign in to YardViz:\n\n"
        f"{link}\n\n"
        "It works for 48 hours. If you didn't ask for it, ignore this email; "
        "unconfirmed addresses are deleted within 7 days.\n\n"
        f"Grant, YardViz\n{site()}\n"
    )
    html = (
        "<p>Hi,</p><p>Here's your link to sign in to YardViz:</p>"
        f'<p><a href="{esc(link)}">Sign in and start your design</a></p>'
        "<p>It works for 48 hours. If you didn't ask for it, ignore this email; "
        "unconfirmed addresses are deleted within 7 days.</p>"
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>'
    )
    send_simple(email, "Your YardViz sign-in link", text, html)


def _lines(pairs):
    return "\n".join(f"{label}: {value}" for label, value in pairs if value)


def _rows(pairs):
    return "".join(
        f"<tr><td><strong>{esc(label)}</strong></td><td>{esc(value)}</td></tr>"
        for label, value in pairs if value
    )


def quote_request(to, partner_name, request, design, before, after, reply_to):
    """Sent to a landscaper the homeowner picked, and to YardViz itself."""
    estimate = design.get("estimate", {})
    prefs = design["prefs"]
    lab = prefs["labels"]
    pairs = [
        ("Homeowner", request["name"]),
        ("Email", request["email"]),
        ("Phone", request.get("phone")),
        ("ZIP code", request["zip"]),
        ("Timeline", request.get("timeline")),
        ("Budget", lab["budget"]),
        ("Area", f'{lab["area"]}, about {prefs["sqft"]} sq ft'),
        ("Style", lab["style"]),
        ("Lawn", lab["lawn"]),
        ("Uses", ", ".join(lab["uses"])),
        ("Wanted features", ", ".join(lab["features"])),
        ("Keep as is", ", ".join(prefs["keep"])),
        ("Sun", lab["sun"]),
        ("Upkeep", lab["upkeep"]),
        ("Avoid", ", ".join(lab["avoid"])),
        ("Homeowner's design notes", prefs.get("notes")),
        ("Notes for landscapers", request.get("notes")),
        ("YardViz ballpark", f'${estimate.get("low", 0):,}-${estimate.get("high", 0):,}' if estimate else ""),
        ("Landscapers chosen", request.get("partner_names")),
    ]
    greeting = f"Hi {partner_name}," if partner_name else "Hi,"
    text = (
        f"{greeting}\n\nA homeowner asked for a quote through YardViz. Their yard photo and the "
        "AI design concept are attached.\n\n" + _lines(pairs) + "\n\n"
        "The design is an AI-generated concept and the ballpark is a rough planning estimate, not a bid. "
        "Please contact the homeowner directly; reply-to is set to their email.\n\n"
        f"YardViz\n{site()}\n"
    )
    html = (
        f"<p>{esc(greeting)}</p><p>A homeowner asked for a quote through YardViz. Their yard photo and "
        "the AI design concept are attached.</p>"
        f'<table cellpadding="4">{_rows(pairs)}</table>'
        "<p>The design is an AI-generated concept and the ballpark is a rough planning estimate, "
        "not a bid. Please contact the homeowner directly; reply-to is set to their email.</p>"
        f'<p>YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>'
    )
    send_with_attachments(
        to,
        f'Quote request: {lab["area"].lower()} in {request["zip"]}, budget {lab["budget"]} (YardViz)',
        text,
        html,
        [("yard-photo.jpg", before, "jpeg"),
         (f"design-concept.{'png' if design.get('after_subtype') == 'png' else 'jpg'}", after,
          design.get("after_subtype", "jpeg"))],
        reply_to=reply_to,
    )


def quote_confirmation(to, name, partner_names, matched_by_yardviz):
    who = (
        f"We sent your request to: {partner_names}."
        if partner_names else ""
    )
    if matched_by_yardviz:
        who = (who + " " if who else "") + (
            "We'll introduce you to up to three licensed local landscapers within two business days."
        )
    text = (
        f"Hi {name},\n\nThanks for your quote request. {who}\n\n"
        "Landscapers contact you directly, and you decide whether to hire anyone. "
        "Check any contractor's license at https://www.cslb.ca.gov/ before you sign.\n\n"
        f"Grant, YardViz\n{site()}\n"
    )
    html = (
        f"<p>Hi {esc(name)},</p><p>Thanks for your quote request. {esc(who)}</p>"
        "<p>Landscapers contact you directly, and you decide whether to hire anyone. "
        'Check any contractor\'s license at <a href="https://www.cslb.ca.gov/">cslb.ca.gov</a> '
        "before you sign.</p>"
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>'
    )
    send_simple(to, "We received your quote request", text, html, reply_to=sender())


def pass_active(to, until_label, designs_per_day):
    """Sent when a Project Pass is turned on (by scripts/grant_pass.py, later by the webhook)."""
    start = f"{site()}/design.html"
    text = (
        "Hi,\n\nThanks for buying the YardViz Project Pass. It's active now, until "
        f"{until_label}: you can create up to {designs_per_day} designs a day, and every design now has a printable plan, "
        "a DIY shopping list with quantities and a lawn rebate pack. Open any design and choose \"Open the printable plan\".\n\n"
        f"Start a design: {start}\n\n"
        "If the Pass isn't right for you, reply within 7 days of your purchase for a full refund.\n\n"
        f"Grant, YardViz\n{site()}\n"
    )
    html = (
        "<p>Hi,</p><p>Thanks for buying the YardViz Project Pass. It's active now, until "
        f"<strong>{esc(until_label)}</strong>: you can create up to {int(designs_per_day)} designs a day, and every design "
        "now has a printable plan, a DIY shopping list with quantities and a lawn rebate pack. Open any design and choose "
        "<em>Open the printable plan</em>.</p>"
        f'<p><a href="{esc(start)}">Start a design</a></p>'
        "<p>If the Pass isn't right for you, reply within 7 days of your purchase for a full refund.</p>"
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>'
    )
    send_simple(to, "Your YardViz Project Pass is active", text, html, reply_to=sender())
