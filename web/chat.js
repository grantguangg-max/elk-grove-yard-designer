// YardViz help chat (ADR-0015). Plain JavaScript, no build step.
// A "Questions?" button opens a small panel. Each question goes to /api/chat,
// which keeps the conversation on the server and answers with Claude Haiku from
// a fixed fact sheet (plus your own Pass and designs, if you're signed in).
(function () {
  "use strict";
  if (window.__yvChat) { return; }
  window.__yvChat = true;

  var KEY = "yv_chat";
  var state = { id: null, turns: [], signedIn: false, busy: false, handoffShown: false };
  var STARTERS = ["How does the free design work?", "What's the Project Pass?", "Do I qualify for the lawn rebate?"];

  function load() {
    try {
      var saved = JSON.parse(sessionStorage.getItem(KEY) || "null");
      if (saved && saved.id) { state.id = saved.id; state.turns = saved.turns || []; state.signedIn = !!saved.signedIn; }
    } catch (e) { /* storage blocked: keep it in memory */ }
    if (!state.id) {
      var bytes = crypto.getRandomValues(new Uint8Array(18)), s = "";
      bytes.forEach(function (b) { s += String.fromCharCode(b); });
      state.id = "c_" + btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    }
  }
  function save() {
    try { sessionStorage.setItem(KEY, JSON.stringify({ id: state.id, turns: state.turns.slice(-40), signedIn: state.signedIn })); } catch (e) { /* ignore */ }
  }

  function el(tag, attrs, text) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === "className") { n.className = attrs[k]; } else { n.setAttribute(k, attrs[k]); } });
    if (text !== undefined) { n.textContent = text; }
    return n;
  }

  // Plain text with safe links: only http(s) URLs and yardviz.com paths become <a>.
  function rich(node, text) {
    var re = /(https?:\/\/[^\s)*]+|yardviz\.com\/[^\s),*]*|grant@yardviz\.com)|\*\*([^*\n]+)\*\*/g, last = 0, m;
    text = String(text);
    while ((m = re.exec(text))) {
      node.appendChild(document.createTextNode(text.slice(last, m.index)));
      if (m[2]) {  // the answer's **bold**, which showed as asterisks (v28.5)
        var strong = document.createElement("strong");
        rich(strong, m[2]);
        node.appendChild(strong);
        last = re.lastIndex;
        continue;
      }
      var raw = m[0].replace(/[.,;:]+$/, "");
      var href = raw.indexOf("@") > 0 ? "mailto:" + raw : (raw.indexOf("http") === 0 ? raw : "https://" + raw);
      var a = el("a", { href: href, rel: "noopener" }, raw);
      if (href.indexOf("https://yardviz.com") !== 0 && href.indexOf("mailto:") !== 0) { a.target = "_blank"; }
      node.appendChild(a);
      last = m.index + raw.length;
      re.lastIndex = last;
    }
    node.appendChild(document.createTextNode(text.slice(last)));
  }

  // ---------- markup ----------
  var button = el("button", { type: "button", className: "yvc-button", "aria-expanded": "false", "aria-controls": "yvc-panel",
                              "aria-label": "Questions? Open the help chat" });
  button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z"/></svg><span>Questions?</span>';
  var panel = el("section", { className: "yvc-panel", id: "yvc-panel", role: "dialog", "aria-label": "YardViz help chat", hidden: "" });
  panel.innerHTML =
    '<header class="yvc-head"><div><strong>YardViz help</strong><span>Automated assistant, not a person · can make mistakes</span></div>' +
    '<button type="button" class="yvc-close" aria-label="Close chat">×</button></header>' +
    '<div class="yvc-log" aria-live="polite"></div>' +
    '<div class="yvc-starters"></div>' +
    '<form class="yvc-handoff" hidden novalidate>' +
    '<p class="yvc-hand-title">Message Grant</p>' +
    '<p class="yvc-hand-note">He reads the chat above and replies by email.</p>' +
    '<input type="email" name="email" placeholder="Your email" autocomplete="email" aria-label="Your email">' +
    '<textarea name="message" rows="3" maxlength="1000" placeholder="What do you need help with?" aria-label="Message for Grant"></textarea>' +
    '<div class="yvc-hand-row"><button type="submit" class="yvc-send-hand">Send to Grant</button><button type="button" class="yvc-cancel">Cancel</button></div>' +
    '<p class="yvc-hand-status" role="status"></p></form>' +
    '<form class="yvc-form"><input type="text" name="q" maxlength="800" placeholder="Ask about designs, the Pass, the rebate…" aria-label="Your question" autocomplete="off">' +
    '<button type="submit" aria-label="Send"><svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button></form>' +
    '<p class="yvc-foot">Chats are saved for 90 days (<a href="/privacy.html">privacy</a>). Don\'t share card numbers or passwords. <button type="button" class="yvc-human">Message Grant</button></p>';

  var log, form, input, starters, hand;

  function bubble(role, text) {
    var b = el("div", { className: "yvc-msg yvc-" + role });
    rich(b, role === "assistant" ? String(text).replace(/^[ \t]*[*-][ \t]+/gm, "• ").replace(/^#+[ \t]+/gm, "") : text);
    log.appendChild(b);
    log.scrollTop = log.scrollHeight;
    return b;
  }

  function renderAll() {
    log.textContent = "";
    bubble("assistant", "Hi! I can answer questions about YardViz designs, the Project Pass, sharing, privacy and the Sacramento lawn rebate." +
      (state.signedIn ? " I can also see your own Pass and designs." : ""));
    state.turns.forEach(function (t) { bubble(t.role, t.text); });
    starters.hidden = state.turns.length > 0;
  }

  function showHandoff(reason) {
    hand.hidden = false;
    hand.email.hidden = state.signedIn;
    hand.querySelector(".yvc-hand-status").textContent = "";
    if (reason && !hand.message.value) { hand.message.value = reason; }
    (state.signedIn ? hand.message : hand.email).focus();
  }

  function ask(text) {
    if (state.busy || !text) { return; }
    state.busy = true;
    starters.hidden = true;
    state.turns.push({ role: "user", text: text });
    bubble("user", text);
    var typing = el("div", { className: "yvc-msg yvc-assistant yvc-typing", "aria-label": "Assistant is typing" });
    typing.innerHTML = "<span></span><span></span><span></span>";
    log.appendChild(typing);
    log.scrollTop = log.scrollHeight;
    save();
    fetch("/api/chat", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversationId: state.id, message: text, page: location.pathname })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (!r.ok) { throw new Error(body.error || "Something went wrong. Please try again."); }
        return body;
      });
    }).then(function (body) {
      typing.remove();
      state.signedIn = !!body.signedIn;
      state.turns.push({ role: "assistant", text: body.reply });
      bubble("assistant", body.reply);
      if (body.handoff) {
        var b = el("button", { type: "button", className: "yvc-inline-hand" }, "Message Grant about this");
        b.addEventListener("click", function () { showHandoff(text); });
        log.appendChild(b);
        log.scrollTop = log.scrollHeight;
      }
      save();
    }).catch(function (err) {
      typing.remove();
      state.turns.pop();
      bubble("error", err.message);
    }).then(function () { state.busy = false; input.focus(); });
  }

  function open() {
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
    document.body.classList.add("yvc-open");
    input.focus();
  }
  function close() {
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
    document.body.classList.remove("yvc-open");
    button.focus();
  }

  function init() {
    load();
    document.body.appendChild(panel);
    document.body.appendChild(button);
    log = panel.querySelector(".yvc-log");
    form = panel.querySelector(".yvc-form");
    input = form.q;
    starters = panel.querySelector(".yvc-starters");
    hand = panel.querySelector(".yvc-handoff");
    STARTERS.forEach(function (q) {
      var b = el("button", { type: "button" }, q);
      b.addEventListener("click", function () { ask(q); });
      starters.appendChild(b);
    });
    renderAll();
    button.addEventListener("click", function () { if (panel.hidden) { open(); } else { close(); } });
    panel.querySelector(".yvc-close").addEventListener("click", close);
    panel.addEventListener("keydown", function (e) { if (e.key === "Escape") { close(); } });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var text = input.value.trim();
      input.value = "";
      ask(text);
    });
    panel.querySelector(".yvc-human").addEventListener("click", function () { showHandoff(""); });
    panel.querySelector(".yvc-cancel").addEventListener("click", function () { hand.hidden = true; input.focus(); });
    hand.addEventListener("submit", function (e) {
      e.preventDefault();
      var status = hand.querySelector(".yvc-hand-status"), sendBtn = hand.querySelector(".yvc-send-hand");
      var email = hand.email.value.trim(), msg = hand.message.value.trim();
      if (!state.signedIn && !/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(email)) { status.textContent = "Please enter your email so Grant can reply."; return; }
      sendBtn.disabled = true;
      status.textContent = "Sending…";
      fetch("/api/chat/handoff", {
        method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversationId: state.id, email: email, message: msg, page: location.pathname })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (body) {
          if (!r.ok) { throw new Error(body.error || "That didn't send. Please email grant@yardviz.com."); }
        });
      }).then(function () {
        hand.hidden = true;
        hand.message.value = "";
        bubble("assistant", "Sent. Grant has this conversation and will reply by email" + (state.signedIn ? " to your account address." : " to " + email + "."));
      }).catch(function (err) { status.textContent = err.message; }).then(function () { sendBtn.disabled = false; });
    });
  }

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", init); } else { init(); }
})();
