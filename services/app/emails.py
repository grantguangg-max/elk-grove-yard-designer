"""All outgoing email goes through SES v2 from one sender address."""
import os
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from common import client, esc
from options import rough_reason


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


def _measured(est):
    """The beds the homeowner measured, which the ballpark then follows (ADR-0076)."""
    return f' in the photo, {int(est["planted_sqft"]):,} sq ft of beds measured by the homeowner' if est.get("measured") else ""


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
        ("Area", f'{lab["area"]}, about {prefs["sqft"]} sq ft{_measured(estimate)}'),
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
        ("Please note", f"{rough_reason(prefs)}, so the design and the ballpark may not be accurate" if rough_reason(prefs) else ""),
        ("Landscapers chosen", request.get("partner_names")),
    ]
    greeting = f"Hi {partner_name}," if partner_name else "Hi,"
    text = (
        f"{greeting}\n\nA homeowner asked for a quote through YardViz. Their yard photo and the "
        "YardViz design concept are attached.\n\n" + _lines(pairs) + "\n\n"
        "The design is a concept image and the ballpark is a rough planning estimate, not a bid. "
        "Please contact the homeowner directly; reply-to is set to their email.\n\n"
        f"YardViz\n{site()}\n"
    )
    html = (
        f"<p>{esc(greeting)}</p><p>A homeowner asked for a quote through YardViz. Their yard photo and "
        "the YardViz design concept are attached.</p>"
        f'<table cellpadding="4">{_rows(pairs)}</table>'
        "<p>The design is a concept image and the ballpark is a rough planning estimate, "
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


def home_quote_request(to, partner_name, request, views, total, attachments, reply_to):
    """A whole-home quote request (ADR-0021): every picked view, one email.
    views: [{"name": "Front yard · Left of the driveway", "design": item}]."""
    low = sum(int((v["design"].get("estimate") or {}).get("low", 0)) for v in views)
    high = sum(int((v["design"].get("estimate") or {}).get("high", 0)) for v in views)
    pairs = [
        ("Homeowner", request["name"]),
        ("Email", request["email"]),
        ("Phone", request.get("phone")),
        ("ZIP code", request["zip"]),
        ("Timeline", request.get("timeline")),
        ("Notes for landscapers", request.get("notes")),
        ("YardViz ballpark, all areas below", f"${low:,}-${high:,}" if high else ""),
        ("Landscapers chosen", request.get("partner_names")),
    ]
    areas = []
    for n, v in enumerate(views, 1):
        d, est = v["design"], v["design"].get("estimate") or {}
        prefs, lab = d.get("prefs") or {}, (d.get("prefs") or {}).get("labels") or {}
        areas.append((f"{n}. {v['name']}", ", ".join(x for x in [
            lab.get("style", ""), f"about {prefs.get('sqft')} sq ft{_measured(est)}" if prefs.get("sqft") else "",
            f"budget {lab.get('budget')}" if lab.get("budget") else "",
            f"ballpark ${int(est.get('low', 0)):,}-${int(est.get('high', 0)):,}" if est.get("high") else "",
            ("keep: " + ", ".join(prefs.get("keep") or [])) if prefs.get("keep") else ""] if x)))
    more = (f"\n\nThe homeowner has {total} designed views in all; the first {len(views)} are attached."
            if total > len(views) else "")
    greeting = f"Hi {partner_name}," if partner_name else "Hi,"
    text = (
        f"{greeting}\n\nA homeowner asked for a quote for several areas of their home through YardViz. For each "
        "area, their photo and the YardViz design concept are attached, numbered as below.\n\n"
        + _lines(pairs) + "\n\nAreas:\n" + _lines(areas) + more + "\n\n"
        "The designs are concept images and the ballparks are rough planning estimates, not bids. Please contact "
        "the homeowner directly; reply-to is set to their email.\n\n"
        f"YardViz\n{site()}\n"
    )
    html = (
        f"<p>{esc(greeting)}</p><p>A homeowner asked for a quote for several areas of their home through YardViz. "
        "For each area, their photo and the YardViz design concept are attached, numbered as below.</p>"
        f'<table cellpadding="4">{_rows(pairs)}</table><p><strong>Areas</strong></p>'
        f'<table cellpadding="4">{_rows(areas)}</table>' + (f"<p>{esc(more.strip())}</p>" if more else "")
        + "<p>The designs are concept images and the ballparks are rough planning estimates, not bids. Please "
        "contact the homeowner directly; reply-to is set to their email.</p>"
        f'<p>YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>'
    )
    send_with_attachments(
        to, f"Quote request: {len(views)} areas of a home in {request['zip']} (YardViz)", text, html,
        attachments, reply_to=reply_to,
    )


def quote_confirmation(to, name, partner_names, matched_by_yardviz, joined=True):
    who = (
        f"We sent your request to: {partner_names}."
        if partner_names else ""
    )
    if matched_by_yardviz:
        who = (who + " " if who else "") + (
            "We'll introduce you to up to three licensed local landscapers within two business days." if joined else
            "We're still signing up licensed local landscapers, so an introduction may take a while. "
            "We'll email you once one who serves your area joins."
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


def pass_active(to, until_label, designs_per_day, designs_total=60):
    """Sent when a Project Pass is turned on (by scripts/grant_pass.py, later by the webhook)."""
    start = f"{site()}/design.html"
    text = (
        "Hi,\n\nThanks for buying the YardViz Project Pass. It's active now, until "
        f"{until_label}: you can create up to {designs_total} designs (up to {designs_per_day} a day), and every design now has a printable plan, "
        "a DIY shopping list with quantities and a lawn rebate pack. Front yard plans also have a planting map from your own measurements and a phone guide to place every plant. Open any design and choose \"Open my project plan\".\n\n"
        f"Start a design: {start}\n\n"
        "If the Pass isn't right for you, reply within 7 days of your purchase for a full refund.\n\n"
        f"Grant, YardViz\n{site()}\n"
    )
    html = (
        "<p>Hi,</p><p>Thanks for buying the YardViz Project Pass. It's active now, until "
        f"<strong>{esc(until_label)}</strong>: you can create up to {int(designs_total)} designs (up to {int(designs_per_day)} a day), and every design "
        "now has a printable plan, a DIY shopping list with quantities and a lawn rebate pack. Front yard plans also have a planting map from your own measurements and a phone guide to place every plant. Open any design and choose "
        "<em>Open my project plan</em>.</p>"
        f'<p><a href="{esc(start)}">Start a design</a></p>'
        "<p>If the Pass isn't right for you, reply within 7 days of your purchase for a full refund.</p>"
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>'
    )
    send_simple(to, "Your YardViz Project Pass is active", text, html, reply_to=sender())


# ---------------- design emails (followups.py, ADR-0017) ----------------

def _footer(unsubscribe_url, address=None, marketing=False):
    why = ("You're getting this because you asked for YardViz updates."
           if marketing else "You're getting this because you made a design on YardViz.")
    stop = "Unsubscribe" if marketing else "Stop design emails"
    text = f"\n--\n{why} {stop}: {unsubscribe_url}\n" + (f"YardViz, {address}\n" if address else "")
    html = (
        '<hr style="border:0;border-top:1px solid #ddd;margin:24px 0 8px">'
        f'<p style="font-size:12px;color:#666">{esc(why)} <a href="{esc(unsubscribe_url)}">{esc(stop)}</a>.'
        + (f"<br>YardViz, {esc(address)}" if address else "") + "</p>"
    )
    return text, html


def _money(n):
    return f"${int(n):,}"


def design_ready(to, facts, unsubscribe_url):
    """Service email: the design someone started has finished."""
    more = "Try another style any time." if facts.get("pass") else "Try another style any time; you get 3 free designs a day."
    rough = f" A rough guess: {facts['rough']}, so the design may not be accurate." if facts.get("rough") else ""
    cost = f"Ballpark cost: {_money(facts['low'])}–{_money(facts['high'])}.{rough}\n" if facts.get("high") else ""
    rebate = (f"Replacing your lawn? City of Sacramento water customers may get up to {_money(facts['rebate'])} back: "
              f"{site()}/rebate.html\n") if facts.get("rebate") else ""
    foot_t, foot_h = _footer(unsubscribe_url)
    text = (
        f"Hi,\n\nYour {facts['style']} design for your {facts['area']} is ready:\n\n{facts['url']}\n\n"
        f"{cost}{rebate}\nWe keep it until {facts['kept_until']}. {more}\n\n"
        f"Grant, YardViz\n{site()}\n{foot_t}"
    )
    html = (
        f"<p>Hi,</p><p>Your <strong>{esc(facts['style'])}</strong> design for your {esc(facts['area'])} is ready.</p>"
        f'<p><a href="{esc(facts["url"])}">See your design</a></p>'
        + (f"<p>Ballpark cost: {_money(facts['low'])}–{_money(facts['high'])}.{esc(rough)}</p>" if facts.get("high") else "")
        + (f'<p>Replacing your lawn? City of Sacramento water customers may get up to {_money(facts["rebate"])} back. '
           f'<a href="{esc(site())}/rebate.html">See if you qualify</a>.</p>' if facts.get("rebate") else "")
        + f"<p>We keep it until {esc(facts['kept_until'])}. {more}</p>"
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>{foot_h}'
    )
    send_simple(to, "Your YardViz design is ready", text, html, reply_to=sender())


def followup_plan(to, facts, unsubscribe_url, address):
    """Day 2: from a picture to a plan you can build (and the rebate)."""
    sample = f"{site()}/plan.html#sample"
    rebate_t = (f"Your design replaces lawn that could earn up to {_money(facts['rebate'])} from the City's rebate, "
                "if you apply before you start work.\n\n") if facts.get("rebate") else ""
    rebate_h = (f"<p>Your design replaces lawn that could earn up to <strong>{_money(facts['rebate'])}</strong> from the "
                "City's rebate, if you apply before you start work.</p>") if facts.get("rebate") else ""
    foot_t, foot_h = _footer(unsubscribe_url, address, marketing=True)
    text = (
        f"Hi,\n\nA picture is the start. To build your {facts['style']} {facts['area']}, you also need to know what to buy, "
        "how much, and what the City's rebate asks for.\n\n" + rebate_t +
        "The Project Pass ($29 once, 7-day refund) adds a printable plan, a DIY shopping list with quantities and a lawn "
        f"rebate pack to every design.\n\nSee a sample plan: {sample}\nYour design: {facts['url']}\n\n"
        f"Grant, YardViz\n{site()}\n{foot_t}"
    )
    html = (
        f"<p>Hi,</p><p>A picture is the start. To build your {esc(facts['style'])} {esc(facts['area'])}, you also need to "
        "know what to buy, how much, and what the City's rebate asks for.</p>" + rebate_h +
        "<p>The Project Pass ($29 once, 7-day refund) adds a printable plan, a DIY shopping list with quantities and a "
        "lawn rebate pack to every design.</p>"
        f'<p><a href="{esc(sample)}">See a sample plan</a> · <a href="{esc(facts["url"])}">Open your design</a></p>'
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>{foot_h}'
    )
    send_simple(to, "From yard design to a plan you can build", text, html, reply_to=sender())


def followup_last(to, facts, unsubscribe_url, address, deadline_label=None):
    """Day 6: the last one. Rebate timing, and other ways to use the design."""
    deadline_t = (f"The City's lawn rebate takes applications until {deadline_label}, and approval has to come "
                  "before any work starts.\n\n") if deadline_label else ""
    deadline_h = (f"<p>The City's lawn rebate takes applications until <strong>{esc(deadline_label)}</strong>, and "
                  "approval has to come before any work starts.</p>") if deadline_label else ""
    foot_t, foot_h = _footer(unsubscribe_url, address, marketing=True)
    text = (
        f"Hi,\n\nThis is my last note about your {facts['style']} {facts['area']} design.\n\n" + deadline_t +
        "Three ways to keep going:\n"
        "- Try another style or a budget version: 3 free designs a day.\n"
        "- Get the Project Pass for the plan, shopping list and rebate pack ($29 once).\n"
        "- Ask a local landscaper for a quote from your design page.\n\n"
        f"Your design: {facts['url']} (kept until {facts['kept_until']})\n\n"
        f"Grant, YardViz\n{site()}\n{foot_t}"
    )
    html = (
        f"<p>Hi,</p><p>This is my last note about your {esc(facts['style'])} {esc(facts['area'])} design.</p>" + deadline_h +
        "<p>Three ways to keep going:</p><ul>"
        "<li>Try another style or a budget version: 3 free designs a day.</li>"
        "<li>Get the Project Pass for the plan, shopping list and rebate pack ($29 once).</li>"
        "<li>Ask a local landscaper for a quote from your design page.</li></ul>"
        f'<p><a href="{esc(facts["url"])}">Open your design</a> (kept until {esc(facts["kept_until"])})</p>'
        f'<p>Grant, YardViz<br><a href="{esc(site())}">{esc(site())}</a></p>{foot_h}'
    )
    send_simple(to, "Your yard design: next steps", text, html, reply_to=sender())
