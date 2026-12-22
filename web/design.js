// The design app. Plain JavaScript, no build step.
// Flow: choose photo -> browser prepares it (resize, re-encode = no EXIF) and checks
// light/sharpness -> upload -> server photo check (is it a yard, size estimate,
// privacy flags, pre-filled choices) -> preferences -> design -> result.
(function () {
  "use strict";

  var MAX_SIDE = 1536;      // long side sent to the server
  var MIN_SIDE = 320;
  var MAX_ASPECT = 2.5;     // the image model's limit
  var POLL_MS = 3000;
  var POLL_LIMIT_MS = 6 * 60 * 1000;

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var state = { me: null, photo: null, check: null, blob: null, editPrefs: null, pollTimer: null, design: null };

  // ---------- API ----------
  function api(path, options) {
    options = options || {};
    var init = { method: options.method || "GET", headers: {}, credentials: "same-origin" };
    if (options.body) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    return fetch(path, init).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (response.status === 401) { showView("signin"); throw new Error(body.error || "Please sign in again."); }
        if (response.status === 429) { throw new Error("Lots of requests right now. Please try again in a minute."); }
        if (!response.ok) { throw new Error(body.error || "Something went wrong. Please try again."); }
        return body;
      });
    });
  }

  // Funnel counts (ADR-0016): fire and forget, never blocks the page.
  function track(name) {
    try {
      fetch("/api/event", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name }), keepalive: true }).catch(function () {});
    } catch (e) { /* ignore */ }
  }

  // ---------- views ----------
  function showView(name) {
    $("#loading").hidden = true;
    $$(".view").forEach(function (v) { v.hidden = v.id !== "view-" + name; });
    window.scrollTo(0, 0);
  }

  function setStatus(el, text, kind) {
    el.textContent = text || "";
    el.className = "form-status " + (kind || "");
  }

  function route() {
    clearTimeout(state.pollTimer);
    var hash = window.location.hash;
    var d = /^#d=([0-9a-f]{32})$/.exec(hash);
    var p = /^#p=([0-9a-f]{32})$/.exec(hash);
    if (d) { loadDesign(d[1], Date.now()); }
    else if (p) { reopenPhoto(p[1]); }
    else if (hash === "#signin") { showSignin(""); }
    else if (hash === "#pass" && state.me.guest) {
      showSignin("Add your email first: the Project Pass belongs to your account. Then you'll go to checkout.");
    }
    else {
      showNew(true);
      if (hash === "#sample") {
        history.replaceState(null, "", window.location.pathname);
        startSample();
      }
      if (hash === "#pass") {
        // "Get the Project Pass" from the home page or a result page goes straight to
        // checkout. Drop the #pass first, so coming back from Stripe doesn't loop.
        history.replaceState(null, "", window.location.pathname);
        var pass = state.me.pass || {};
        if (passOffer()) { $("#pass-card").hidden = false; startCheckout($("#pass-btn"), $("#pass-status"), $("#pass-card")); }
        else {
          var note = $("#pass-note");
          note.textContent = pass.active_until
            ? "You already have the Project Pass, active until " + pass.active_until_label + "."
            : "The Project Pass isn't available right now. Please try again later, or email grant@yardviz.com.";
          note.hidden = false;
          note.scrollIntoView({ block: "center" });
        }
      }
    }
  }

  function start() {
    api("/api/me").then(function (me) {
      state.me = me;
      $(".account").hidden = false;
      $(".who").textContent = me.guest ? "" : me.email;
      $("#signout").textContent = me.guest ? "Sign in" : "Sign out";
      route();
    }).catch(function () { /* 401 already showed the sign-in view */ });
    window.addEventListener("hashchange", route);
    $("#signout").addEventListener("click", function () {
      if (state.me && state.me.guest) { window.location.hash = "signin"; return; }
      api("/api/auth/logout", { method: "POST" }).then(function () { window.location.href = "/"; });
    });
  }

  function showSignin(note) {
    var el = $("#signin-note");
    el.textContent = note || "";
    el.hidden = !note;
    showView("signin");
  }

  function passOffer() {
    var pass = state.me && state.me.pass;
    return pass && pass.available && !pass.active_until && !pass.pending ? pass : null;
  }

  function refreshPass() {
    var me = state.me, pass = me.pass || {};
    var offer = passOffer();
    // Ask for money only once there's a reason: today's free designs are used up.
    // Otherwise the offer waits for the result page, right under the design.
    $("#pass-card").hidden = !offer || me.designs_left_today > 0 || !!me.guest;
    if (offer) {
      $("#pass-price").textContent = offer.price;
      $("#pass-per-day").textContent = offer.designs_per_day;
      $("#pass-days").textContent = offer.days;
    }
    var owned = $("#pass-owned");
    if (pass.active_until) {
      $("#pass-owned-title").textContent = "Your Project Pass is active";
      $("#pass-owned-text").textContent = "Up to " + pass.designs_per_day + " designs a day until " +
        pass.active_until_label + ". Thanks for supporting YardViz!";
    } else if (pass.pending) {
      $("#pass-owned-title").textContent = "Payment received, thank you";
      $("#pass-owned-text").textContent = "We're switching on your Project Pass, usually within a few hours and " +
        "always within one business day. We'll email you when it's on. Your free designs work in the meantime.";
    }
    owned.hidden = !(pass.active_until || pass.pending);
    return pass;
  }

  function refreshQuota() {
    var me = state.me;
    var pass = refreshPass();
    var left = me.designs_left_today;
    $("#guest-note").hidden = !me.guest;
    $("#guest-terms").hidden = !me.guest;
    var note = me.guest ? guestQuotaNote(me) : left > 0
      ? "You can create " + left + " more design" + (left === 1 ? "" : "s") + " today."
      : (pass.active_until ? "You've used today's designs. Come back tomorrow for more."
        : "You've used today's free designs. Come back tomorrow" + (passOffer() ? ", or get the Project Pass below." : " for more."));
    $("#quota-note").textContent = note;
    $("#sample-btn").disabled = me.designs_left_today <= 0 || me.designs_enabled === false;
    $("#paused-note").hidden = me.designs_enabled !== false;
    var blocked = me.designs_left_today <= 0 || me.designs_enabled === false;
    $("#step-photo input[type=file]").disabled = blocked;
    $("#design-form button[type=submit]").disabled = blocked;
  }

  function guestQuotaNote(me) {
    if (me.designs_left_today > 0) { return "Your first design is free. No email needed."; }
    if (me.guest_pool_full && !(me.designs || []).length) {
      return "Today's free trial designs are all taken. Sign in with your email to design now, or come back tomorrow.";
    }
    return "That's today's free trial design. Save it with your email to get " +
      Math.max(0, (me.signed_in_daily_limit || 3) - (me.daily_limit || 1)) + " more today.";
  }

  function showNew(reset) {
    if (reset) { resetPhoto(); }
    refreshQuota();
    renderHistory(state.me.designs || []);
    showView("new");
  }

  function renderHistory(designs) {
    var list = $(".history-list");
    list.innerHTML = "";
    designs.forEach(function (d) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = "#d=" + d.id;
      a.textContent = (d.area || "Yard") + " · " + (d.style || "") + " · " + new Date(d.created_at * 1000).toLocaleDateString();
      li.appendChild(a);
      var s = document.createElement("span");
      s.className = "status status-" + d.status;
      s.textContent = { done: "Ready", queued: "Working", processing: "Working", rejected: "Photo problem", failed: "Failed" }[d.status] || d.status;
      li.appendChild(s);
      list.appendChild(li);
    });
    $("#history").hidden = designs.length === 0;
  }

  // ---------- step 1: photo ----------
  function resetPhoto() {
    state.photo = null; state.check = null; state.blob = null;
    $(".photo-row").hidden = true;
    $("#cover-tool").hidden = true;
    $("#design-form").hidden = true;
    $("#step-area").hidden = true;
    $(".file-name").textContent = "No photo chosen";
    $("#step-photo input[type=file]").value = "";
    setStatus($("#photo-status"), "");
  }

  function decode(file) {
    if (window.createImageBitmap) {
      return createImageBitmap(file, { imageOrientation: "from-image" }).catch(function () { return decodeWithImg(file); });
    }
    return decodeWithImg(file);
  }

  function decodeWithImg(file) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.onload = function () { resolve(img); };
      img.onerror = function () { reject(new Error("decode")); };
      img.src = URL.createObjectURL(file);
    });
  }

  // Resize, crop extreme panoramas and re-encode as JPEG. Re-encoding through a
  // canvas drops EXIF data (including GPS) before the photo leaves the device.
  function preparePhoto(file) {
    return decode(file).then(function (img) {
      var w = img.width, h = img.height;
      if (Math.min(w, h) < MIN_SIDE) { throw new Error("That photo is too small. Please use a larger photo."); }
      var sx = 0, sy = 0, sw = w, sh = h;
      if (w / h > MAX_ASPECT) { sw = Math.round(h * MAX_ASPECT); sx = Math.round((w - sw) / 2); }
      if (h / w > MAX_ASPECT) { sh = Math.round(w * MAX_ASPECT); sy = Math.round((h - sh) / 2); }
      var scale = Math.min(1, MAX_SIDE / Math.max(sw, sh));
      var canvas = document.createElement("canvas");
      canvas.width = Math.max(MIN_SIDE, Math.round(sw * scale / 64) * 64);
      canvas.height = Math.max(MIN_SIDE, Math.round(sh * scale / 64) * 64);
      canvas.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
      return { canvas: canvas, portrait: h > w, warnings: localChecks(canvas) };
    }).catch(function (err) {
      if (err && err.message && err.message.indexOf("photo") >= 0) { throw err; }
      throw new Error("We couldn't open that photo. Please use a JPEG or PNG. On an iPhone, choose the photo " +
        "from Safari, or set Settings › Camera › Formats to Most Compatible.");
    });
  }

  function toBlob(canvas) {
    return new Promise(function (resolve, reject) {
      canvas.toBlob(function (blob) { if (blob) { resolve(blob); } else { reject(new Error("encode")); } }, "image/jpeg", 0.88);
    });
  }

  // Free checks in the browser: brightness and sharpness on a small grayscale copy.
  function localChecks(canvas) {
    var size = 256;
    var c = document.createElement("canvas");
    c.width = size; c.height = Math.round(size * canvas.height / canvas.width);
    var ctx = c.getContext("2d");
    ctx.drawImage(canvas, 0, 0, c.width, c.height);
    var data = ctx.getImageData(0, 0, c.width, c.height).data;
    var gray = new Float32Array(c.width * c.height), sum = 0;
    for (var i = 0, j = 0; i < data.length; i += 4, j++) {
      gray[j] = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      sum += gray[j];
    }
    var mean = sum / gray.length;
    // Variance of the Laplacian: low means few sharp edges (blur).
    var lapSum = 0, lapSq = 0, n = 0, W = c.width;
    for (var y = 1; y < c.height - 1; y++) {
      for (var x = 1; x < W - 1; x++) {
        var k = y * W + x;
        var lap = gray[k - W] + gray[k + W] + gray[k - 1] + gray[k + 1] - 4 * gray[k];
        lapSum += lap; lapSq += lap * lap; n++;
      }
    }
    var variance = lapSq / n - Math.pow(lapSum / n, 2);
    var warnings = [];
    if (mean < 70) { warnings.push("The photo looks dark. A daytime photo gives better results."); }
    if (variance < 40) { warnings.push("The photo looks blurry. Hold the phone steady or tap to focus."); }
    return warnings;
  }

  function onPhotoChosen(file) {
    var statusEl = $("#photo-status");
    $(".file-name").textContent = file.name;
    $("#design-form").hidden = true;
    setStatus(statusEl, "Preparing your photo…");
    preparePhoto(file).then(function (prepared) {
      state.canvas = prepared.canvas;
      state.localWarnings = prepared.warnings.concat(prepared.portrait ?
        ["Tip: a sideways (landscape) photo usually shows more of the yard."] : []);
      return toBlob(prepared.canvas);
    }).then(function (blob) {
      uploadAndCheck(blob);
    }).catch(function (err) { setStatus(statusEl, err.message, "error"); });
  }

  function uploadAndCheck(blob, replaces) {
    var statusEl = $("#photo-status");
    state.blob = blob;
    $(".photo-row").hidden = false;
    $(".preview").src = URL.createObjectURL(blob);
    showCheck({ verdict: "checking" });
    setStatus(statusEl, "");
    api("/api/uploads", { method: "POST", body: { agree: true } }).then(function (target) {
      var data = new FormData();
      Object.keys(target.fields).forEach(function (k) { data.append(k, target.fields[k]); });
      data.append("file", blob, "yard.jpg");
      return fetch(target.url, { method: "POST", body: data }).then(function (response) {
        if (!response.ok) { throw new Error("The photo upload failed. Please try again."); }
        return api("/api/photos/check", { method: "POST", body: { key: target.key, replaces: replaces || "" } });
      });
    }).then(checked).catch(function (err) {
      showCheck({ verdict: "error" });
      setStatus(statusEl, err.message, "error");
    });
  }

  function checked(result) {
    state.check = result;
    state.photo = result.photoId || null;
    if (state.me.guest) { state.me.guest_started = true; }
    showCheck(result);
    if (result.verdict === "ok" || (result.verdict === "warn" && !(result.privacy || []).length)) {
      openArea(result, null, null);
    }
  }

  // The sample yard (ADR-0017): a ready-checked photo, for visitors without one handy.
  function startSample() {
    var statusEl = $("#photo-status");
    if (state.me.designs_left_today <= 0) { return; }
    resetPhoto();
    $(".photo-row").hidden = false;
    $(".file-name").textContent = "Sample yard";
    showCheck({ verdict: "checking" });
    setStatus(statusEl, "");
    api("/api/sample", { method: "POST", body: { agree: true } }).then(function (result) {
      $(".preview").src = result.photoUrl;
      checked(result);
      $("#step-photo").scrollIntoView({ block: "start", behavior: "smooth" });
    }).catch(function (err) {
      $(".photo-row").hidden = true;
      setStatus(statusEl, err.message, "error");
    });
  }

  var PRIVACY_WORDS = { people: "people", house_number: "a house number", license_plate: "a license plate" };

  function showCheck(result) {
    var panel = $(".check-panel");
    var status = $(".check-status", panel);
    var warnings = (state.localWarnings || []).concat(result.warnings || []);
    $(".check-summary", panel).textContent = result.summary || "";
    $(".check-tip", panel).textContent = result.tip || "";
    var list = $(".check-warnings", panel);
    list.innerHTML = "";
    $(".privacy-box", panel).hidden = true;
    if (result.verdict === "checking") {
      status.className = "check-status checking";
      status.textContent = "Checking your photo…";
      $(".check-tip", panel).textContent = "";
      return;
    }
    if (result.verdict === "error") { status.textContent = ""; return; }
    if (result.verdict === "reject") {
      status.className = "check-status bad";
      status.textContent = result.message || "We can't use this photo.";
      $("#design-form").hidden = true;
      return;
    }
    status.className = "check-status good";
    status.textContent = warnings.length ? "✓ We can use this photo, with a few notes:" : "✓ Your photo looks great.";
    warnings.forEach(function (w) {
      var li = document.createElement("li");
      li.textContent = w;
      list.appendChild(li);
    });
    var privacy = result.privacy || [];
    if (privacy.length) {
      var words = privacy.map(function (p) { return PRIVACY_WORDS[p]; });
      var text = words.length > 1 ? words.slice(0, -1).join(", ") + " and " + words[words.length - 1] : words[0];
      $(".privacy-text", panel).textContent = "we noticed " + text + " in it.";
      $(".privacy-box", panel).hidden = false;
    }
  }

  // ---------- cover-up tool ----------
  var cover = { rects: [], drag: null, scale: 1 };

  function openCover() {
    var canvas = $("#cover-canvas");
    var src = state.canvas;
    canvas.width = src.width; canvas.height = src.height;
    cover.rects = [];
    drawCover();
    $("#cover-tool").hidden = false;
    $("#cover-tool").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function pixelate(ctx, source, r) {
    var block = Math.max(8, Math.round(Math.max(r.w, r.h) / 12));
    var tiny = document.createElement("canvas");
    tiny.width = Math.max(1, Math.round(r.w / block));
    tiny.height = Math.max(1, Math.round(r.h / block));
    tiny.getContext("2d").drawImage(source, r.x, r.y, r.w, r.h, 0, 0, tiny.width, tiny.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(tiny, 0, 0, tiny.width, tiny.height, r.x, r.y, r.w, r.h);
    ctx.imageSmoothingEnabled = true;
  }

  function drawCover() {
    var canvas = $("#cover-canvas");
    var ctx = canvas.getContext("2d");
    ctx.drawImage(state.canvas, 0, 0);
    cover.rects.forEach(function (r) { pixelate(ctx, state.canvas, r); });
    // Outline covered areas in the editor only (not in the uploaded photo).
    ctx.strokeStyle = "#b8683f"; ctx.lineWidth = Math.max(2, canvas.width / 400);
    cover.rects.forEach(function (r) { ctx.strokeRect(r.x, r.y, r.w, r.h); });
    if (cover.drag) {
      var d = normal(cover.drag);
      ctx.strokeStyle = "#fff"; ctx.lineWidth = Math.max(2, canvas.width / 300);
      ctx.setLineDash([10, 6]); ctx.strokeRect(d.x, d.y, d.w, d.h); ctx.setLineDash([]);
    }
  }

  function normal(d) {
    return { x: Math.min(d.x0, d.x1), y: Math.min(d.y0, d.y1), w: Math.abs(d.x1 - d.x0), h: Math.abs(d.y1 - d.y0) };
  }

  function canvasPoint(event) {
    var canvas = $("#cover-canvas");
    var rect = canvas.getBoundingClientRect();
    return { x: (event.clientX - rect.left) * canvas.width / rect.width, y: (event.clientY - rect.top) * canvas.height / rect.height };
  }

  function wireCover() {
    var canvas = $("#cover-canvas");
    canvas.addEventListener("pointerdown", function (e) {
      var p = canvasPoint(e);
      cover.drag = { x0: p.x, y0: p.y, x1: p.x, y1: p.y };
      canvas.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    canvas.addEventListener("pointermove", function (e) {
      if (!cover.drag) { return; }
      var p = canvasPoint(e);
      cover.drag.x1 = p.x; cover.drag.y1 = p.y;
      drawCover();
    });
    canvas.addEventListener("pointerup", function () {
      if (!cover.drag) { return; }
      var r = normal(cover.drag);
      cover.drag = null;
      if (r.w > 6 && r.h > 6) { cover.rects.push(r); }
      drawCover();
    });
    $("#cover-undo").addEventListener("click", function () { cover.rects.pop(); drawCover(); });
    $("#cover-cancel").addEventListener("click", function () { $("#cover-tool").hidden = true; });
    $("#cover-done").addEventListener("click", function () {
      if (!cover.rects.length) { $("#cover-tool").hidden = true; return; }
      var out = document.createElement("canvas");
      out.width = state.canvas.width; out.height = state.canvas.height;
      var ctx = out.getContext("2d");
      ctx.drawImage(state.canvas, 0, 0);
      cover.rects.forEach(function (r) { pixelate(ctx, state.canvas, r); });
      state.canvas = out;
      $("#cover-tool").hidden = true;
      var replaced = state.photo;
      toBlob(out).then(function (blob) { uploadAndCheck(blob, replaced); });
    });
    $("#open-cover").addEventListener("click", openCover);
    $("#privacy-ok").addEventListener("click", function () {
      $(".privacy-box").hidden = true;
      openArea(state.check, null, null);
    });
  }

  // ---------- step 2: mark the area to redesign (ADR-0018) ----------
  // The mask lives on an offscreen canvas at the photo's shape (long side at
  // most 1024 px): opaque = redesign. The visible canvas shows it tinted green.
  var areaTool = (function () {
    var tool = { ready: false, mode: "paint", size: 3, undo: [], drawing: false, last: null, cursor: null };
    var view, vctx, mask, mctx, tint, tctx;
    var SIZES = [0.012, 0.022, 0.035, 0.055, 0.085];
    var GREEN = "rgba(52, 168, 103, 0.45)";

    function setup(width, height) {
      var scale = Math.min(1, 1024 / Math.max(width, height));
      mask = mask || document.createElement("canvas");
      mask.width = Math.max(1, Math.round(width * scale));
      mask.height = Math.max(1, Math.round(height * scale));
      mctx = mask.getContext("2d");
      mctx.clearRect(0, 0, mask.width, mask.height);
      tint = tint || document.createElement("canvas");
      tint.width = mask.width; tint.height = mask.height;
      tctx = tint.getContext("2d");
      tool.undo = [];
      tool.ready = true;
      resize();
    }

    function resize() {
      if (!tool.ready) { return; }
      var box = view.getBoundingClientRect();
      var ratio = window.devicePixelRatio || 1;
      view.width = Math.max(1, Math.round(box.width * ratio));
      view.height = Math.max(1, Math.round(box.height * ratio));
      draw();
    }

    function draw() {
      if (!tool.ready) { return; }
      tctx.globalCompositeOperation = "source-over";
      tctx.clearRect(0, 0, tint.width, tint.height);
      tctx.drawImage(mask, 0, 0);
      tctx.globalCompositeOperation = "source-in";
      tctx.fillStyle = GREEN;
      tctx.fillRect(0, 0, tint.width, tint.height);
      vctx.clearRect(0, 0, view.width, view.height);
      vctx.drawImage(tint, 0, 0, view.width, view.height);
      if (tool.cursor) {
        var r = radius() * view.width / mask.width;
        vctx.beginPath();
        vctx.arc(tool.cursor.x * view.width, tool.cursor.y * view.height, r, 0, Math.PI * 2);
        vctx.lineWidth = 3; vctx.strokeStyle = "#ffffff"; vctx.stroke();
        vctx.lineWidth = 1.5; vctx.strokeStyle = "#15231B"; vctx.stroke();
      }
    }

    function radius() { return SIZES[tool.size - 1] * Math.max(mask.width, mask.height); }

    function point(event) {
      var box = view.getBoundingClientRect();
      return { x: Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)),
               y: Math.min(1, Math.max(0, (event.clientY - box.top) / box.height)) };
    }

    function snapshot() {
      tool.undo.push(mctx.getImageData(0, 0, mask.width, mask.height));
      if (tool.undo.length > 12) { tool.undo.shift(); }
    }

    function stroke(from, to) {
      mctx.globalCompositeOperation = tool.mode === "erase" ? "destination-out" : "source-over";
      mctx.strokeStyle = "#ffffff"; mctx.fillStyle = "#ffffff";
      mctx.lineCap = "round"; mctx.lineJoin = "round";
      mctx.lineWidth = radius() * 2;
      mctx.beginPath();
      mctx.moveTo(from.x * mask.width, from.y * mask.height);
      mctx.lineTo(to.x * mask.width + 0.01, to.y * mask.height);
      mctx.stroke();
      mctx.globalCompositeOperation = "source-over";
    }

    function fillPolygons(areas) {
      mctx.globalCompositeOperation = "source-over";
      mctx.fillStyle = "#ffffff";
      (areas || []).forEach(function (a) {
        var pts = a.points || [];
        if (pts.length < 3) { return; }
        mctx.beginPath();
        pts.forEach(function (p, i) {
          var x = p[0] / 1000 * mask.width, y = p[1] / 1000 * mask.height;
          if (i) { mctx.lineTo(x, y); } else { mctx.moveTo(x, y); }
        });
        mctx.closePath();
        mctx.fill();
      });
      draw();
    }

    function coverage() {
      if (!tool.ready) { return 0; }
      var data = mctx.getImageData(0, 0, mask.width, mask.height).data, on = 0, n = 0;
      for (var i = 3; i < data.length; i += 16) { n++; if (data[i] > 127) { on++; } }
      return n ? on / n : 0;
    }

    function exportMask() { return mask.toDataURL("image/png"); }

    function loadMaskUrl(url) {
      return new Promise(function (resolve) {
        var img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = function () {
          // The saved view is a see-through green PNG: any visible pixel was marked.
          var tmp = document.createElement("canvas");
          tmp.width = mask.width; tmp.height = mask.height;
          var t = tmp.getContext("2d");
          t.drawImage(img, 0, 0, mask.width, mask.height);
          var px = t.getImageData(0, 0, mask.width, mask.height);
          for (var i = 3; i < px.data.length; i += 4) {
            var on = px.data[i] > 20;
            px.data[i - 3] = 255; px.data[i - 2] = 255; px.data[i - 1] = 255; px.data[i] = on ? 255 : 0;
          }
          mctx.putImageData(px, 0, 0);
          draw();
          resolve(true);
        };
        img.onerror = function () { resolve(false); };
        img.src = url;
      });
    }

    function wire() {
      view = $("#area-canvas");
      vctx = view.getContext("2d");
      view.addEventListener("pointerdown", function (event) {
        if (!tool.ready) { return; }
        event.preventDefault();
        view.setPointerCapture(event.pointerId);
        snapshot();
        tool.drawing = true;
        tool.last = point(event);
        stroke(tool.last, tool.last);
        tool.cursor = tool.last;
        draw();
      });
      view.addEventListener("pointermove", function (event) {
        if (!tool.ready) { return; }
        var p = point(event);
        if (tool.drawing) { stroke(tool.last, p); tool.last = p; }
        tool.cursor = event.pointerType === "mouse" || tool.drawing ? p : null;
        draw();
      });
      function end() {
        if (tool.drawing) { tool.drawing = false; updateStatus(); }
        tool.cursor = null;
        draw();
      }
      view.addEventListener("pointerup", end);
      view.addEventListener("pointercancel", end);
      view.addEventListener("pointerleave", function () { if (!tool.drawing) { tool.cursor = null; draw(); } });
      $$(".area-tool").forEach(function (b) {
        b.addEventListener("click", function () {
          tool.mode = b.getAttribute("data-tool");
          $$(".area-tool").forEach(function (o) { o.setAttribute("aria-pressed", o === b ? "true" : "false"); });
          badge();
        });
      });
      $("#area-size").addEventListener("input", function () { tool.size = parseInt(this.value, 10) || 3; });
      $("#area-undo").addEventListener("click", function () {
        var last = tool.undo.pop();
        if (last) { mctx.putImageData(last, 0, 0); draw(); updateStatus(); }
      });
      window.addEventListener("resize", resize);
    }

    function badge() {
      var b = $("#area-badge");
      b.hidden = !tool.ready;
      b.textContent = tool.mode === "erase" ? "Erasing" : "Painting";
    }

    tool.setup = setup; tool.resize = resize; tool.fillPolygons = fillPolygons; tool.coverage = coverage;
    tool.exportMask = exportMask; tool.loadMaskUrl = loadMaskUrl; tool.wire = wire; tool.badge = badge;
    tool.snapshot = function () { if (tool.ready) { snapshot(); } };
    tool.reset = function () { tool.ready = false; tool.undo = []; };
    return tool;
  })();

  function updateStatus() {
    var covered = areaTool.coverage();
    var status = $("#area-status");
    if (covered < 0.005) {
      status.textContent = "Nothing marked yet. Paint the areas to redesign, or let us mark them.";
    } else {
      status.textContent = "Marked " + Math.max(1, Math.round(covered * 100)) + "% of the photo. Paint or erase to adjust.";
    }
  }

  function suggestArea(photoId, message) {
    var button = $("#area-auto");
    var status = $("#area-status");
    if (!photoId) { return Promise.resolve(); }
    button.disabled = true;
    status.textContent = message || "Marking the lawn and beds…";
    return api("/api/photos/" + photoId + "/area", { method: "POST", body: {} }).then(function (result) {
      var areas = result.areas || [];
      if (areas.length) {
        areaTool.snapshot();
        areaTool.fillPolygons(areas);
        updateStatus();
        status.textContent += " We marked the lawn and beds; check the edges.";
      } else {
        status.textContent = result.message || "Please paint the areas you want redesigned.";
      }
    }).catch(function () {
      status.textContent = "We couldn't mark it automatically. Please paint the areas you want redesigned.";
    }).then(function () { button.disabled = false; });
  }

  function openArea(check, prefs, maskUrl) {
    var step = $("#step-area");
    var photo = $("#area-photo");
    areaTool.reset();
    $("#design-form").hidden = true;
    step.hidden = false;
    state.areaCheck = check;
    state.areaPrefs = prefs;
    var src = check.photoUrl || $(".preview").src;
    photo.onload = function () {
      areaTool.setup(photo.naturalWidth, photo.naturalHeight);
      areaTool.badge();
      updateStatus();
      if (maskUrl) {
        areaTool.loadMaskUrl(maskUrl).then(function (ok) {
          if (ok) { updateStatus(); } else { suggestArea(state.photo); }
        });
      } else {
        suggestArea(state.photo);
      }
    };
    photo.src = src;
    if (photo.complete && photo.naturalWidth && photo.src === src) { photo.onload(); }
  }

  function wireArea() {
    areaTool.wire();
    $("#area-auto").addEventListener("click", function () { suggestArea(state.photo); });
    $("#area-next").addEventListener("click", function () {
      if (areaTool.coverage() < 0.005) {
        $("#area-status").textContent = "Please mark at least one area to redesign.";
        return;
      }
      openPreferences(state.areaCheck, state.areaPrefs);
      $("#design-form").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    $("#mask-show").addEventListener("change", function () { $("#compare-mask").hidden = !this.checked; });
  }

  // ---------- steps 3-5: preferences ----------
  function setRadio(form, name, value) {
    var input = value && form.querySelector("input[name=" + name + "][value='" + value + "']");
    if (input) { input.checked = true; }
  }

  function setChecks(form, name, values) {
    $$("input[name=" + name + "]", form).forEach(function (c) { c.checked = (values || []).indexOf(c.value) >= 0; });
  }

  function openPreferences(check, prefs) {
    var form = $("#design-form");
    var fill = check.prefill || {};
    var last = prefs || state.me.last_prefs || {};
    // Choices remembered from last time (style, budget, uses...), then this photo's findings.
    setRadio(form, "style", last.style);
    setRadio(form, "budget", last.budget || "not_sure");
    setChecks(form, "uses", last.uses);
    setChecks(form, "features", last.features);
    setRadio(form, "upkeep", last.upkeep || "not_sure");
    setRadio(form, "colors", last.colors || "no_pref");
    setChecks(form, "avoid", last.avoid);
    setRadio(form, "change", last.change || "balanced");
    form.elements.notes.value = (prefs && prefs.notes) || "";
    // Fine-tune stays folded for a first design; open it when choices from before live inside it.
    $(".fine-tune", form).open = ((last.uses || []).length + (last.features || []).length + (last.avoid || []).length) > 0 ||
      (last.upkeep && last.upkeep !== "not_sure") || (last.colors && last.colors !== "no_pref") || !!(prefs && prefs.notes);

    setRadio(form, "area", (prefs && prefs.area) || fill.area || "front");
    setRadio(form, "sun", (prefs && prefs.sun) || fill.sun || "not_sure");
    var sunHint = $(".sun-hint", form);
    sunHint.hidden = !fill.sun;
    sunHint.textContent = fill.sun ? "Pre-filled from your photo. Change it if you know better." : "";

    var hint = $(".estimate-hint", form);
    var sqft = form.elements.sqft;
    state.estimateValue = null;
    if (fill.sqft_low && fill.sqft_high) {
      var mid = Math.round((fill.sqft_low + fill.sqft_high) / 2 / 10) * 10;
      state.estimateValue = mid;
      hint.hidden = false;
      hint.textContent = "From your photo we estimate about " + fill.sqft_low.toLocaleString() + "–" +
        fill.sqft_high.toLocaleString() + " sq ft" + (fill.sqft_basis ? " (judged from the " + fill.sqft_basis.replace(/^the /i, "") + ")" : "") +
        ". Please confirm or adjust it. It drives the cost estimate.";
      sqft.value = (prefs && prefs.sqft) || mid;
    } else {
      hint.hidden = true;
      sqft.value = (prefs && prefs.sqft) || 600;
    }

    var hasLawn = fill.has_lawn !== false;
    $("#lawn-set").hidden = !hasLawn;
    setRadio(form, "lawn", (prefs && prefs.lawn !== "no_lawn" && prefs.lawn) || "replace_part");

    var keepBox = $("#keep-options");
    keepBox.innerHTML = "";
    var candidates = fill.keep_candidates || [];
    candidates.forEach(function (name) {
      var label = document.createElement("label");
      label.className = "chip";
      var input = document.createElement("input");
      input.type = "checkbox"; input.name = "keep"; input.value = name;
      input.checked = prefs ? (prefs.keep || []).indexOf(name) >= 0 : true;
      var span = document.createElement("span");
      span.textContent = name;
      label.appendChild(input); label.appendChild(document.createTextNode(" ")); label.appendChild(span);
      keepBox.appendChild(label);
    });
    $("#keep-set").hidden = candidates.length === 0;
    form.hidden = false;
    setStatus($(".form-status", form), "");
  }

  function reopenPhoto(photoId) {
    api("/api/photos/" + photoId).then(function (check) {
      showNew(false);
      resetPhoto();
      state.photo = photoId;
      state.check = check;
      state.localWarnings = [];
      $(".photo-row").hidden = false;
      $(".preview").src = check.photoUrl;
      $(".file-name").textContent = "Your earlier photo";
      showCheck(check);
      $(".privacy-box").hidden = true;
      openArea(check, state.editPrefs, state.editMaskUrl);
      state.editPrefs = null;
      state.editMaskUrl = null;
      $("#step-area").scrollIntoView({ behavior: "smooth", block: "start" });
    }).catch(function (err) {
      showNew(true);
      setStatus($("#photo-status"), err.message, "error");
    });
  }

  function wireDesignForm() {
    var form = $("#design-form");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var statusEl = $(".form-status", form);
      var f = form.elements;
      var sqft = parseInt(f.sqft.value, 10);
      if (!state.photo) { return setStatus(statusEl, "Please choose a photo of your yard.", "error"); }
      if (!(sqft >= 50 && sqft <= 20000)) { return setStatus(statusEl, "Please enter a size between 50 and 20,000 sq ft.", "error"); }
      var checked = function (name) { return $$("input[name=" + name + "]:checked", form).map(function (c) { return c.value; }); };
      var body = {
        photoId: state.photo,
        area: f.area.value, sqft: sqft, sqftFromEstimate: state.estimateValue === sqft,
        style: f.style.value, budget: f.budget.value,
        uses: checked("uses"), features: checked("features"), keep: checked("keep"),
        lawn: $("#lawn-set").hidden ? "no_lawn" : f.lawn.value,
        sun: f.sun.value, upkeep: f.upkeep.value, colors: f.colors.value,
        avoid: checked("avoid"), change: f.change.value, notes: f.notes.value.trim()
      };
      if (areaTool.ready) {
        if (areaTool.coverage() < 0.005) {
          $("#step-area").scrollIntoView({ behavior: "smooth", block: "start" });
          return setStatus(statusEl, "Please mark at least one area to redesign (step 2).", "error");
        }
        body.mask = areaTool.exportMask();
      }
      var button = $("button[type=submit]", form);
      button.disabled = true;
      setStatus(statusEl, "Starting your design…");
      api("/api/designs", { method: "POST", body: body }).then(function (result) {
        state.me.designs_left_today = Math.max(0, state.me.designs_left_today - 1);
        state.me.last_prefs = body;
        window.location.hash = "d=" + result.id;
      }).catch(function (err) {
        setStatus(statusEl, err.message, "error");
      }).then(function () { button.disabled = false; });
    });
  }

  // ---------- design status and result ----------
  function loadDesign(id, startedAt) {
    api("/api/designs/" + id).then(function (d) {
      if (d.status === "done") { state.progressStarted = null; return renderResult(d); }
      if (d.status === "rejected" || d.status === "failed") {
        $("#problem-text").textContent = d.message || "Something went wrong. Please try another photo.";
        return showView("problem");
      }
      showProgress(d.status);
      if (Date.now() - startedAt > POLL_LIMIT_MS) {
        $("#progress-text").textContent = "This is taking longer than usual. Refresh this page in a few minutes; your design will appear here.";
        return;
      }
      state.pollTimer = setTimeout(function () { loadDesign(id, startedAt); }, POLL_MS);
    }).catch(function (err) {
      $("#problem-text").textContent = err.message;
      showView("problem");
    });
  }

  var PROGRESS_NOW = [
    "Checking sun, size and what to keep…",
    "Choosing plants that thrive in Sacramento summers…",
    "Placing plants in drifts and layers, tallest at the back…",
    "Pricing the plan against your budget…",
    "Drawing your new yard…",
    "Checking the drawing against your photo…"
  ];

  function showProgress(status) {
    var now = $("#progress-now");
    if (!state.progressStarted) { state.progressStarted = Date.now(); }
    var i = Math.min(PROGRESS_NOW.length - 1, Math.floor((Date.now() - state.progressStarted) / 9000));
    now.textContent = PROGRESS_NOW[i];
    var order = ["queued", "processing", "done"];
    var reached = order.indexOf(status);
    $$(".progress-steps li").forEach(function (li, i) {
      li.className = i < reached ? "done" : i === reached ? "active" : "";
    });
    if ($("#view-progress").hidden) { showView("progress"); }
  }

  function fillList(el, items, render) {
    el.innerHTML = "";
    (items || []).forEach(function (item) {
      var li = document.createElement("li");
      render(li, item);
      el.appendChild(li);
    });
  }

  function money(n) { return "$" + Number(n).toLocaleString("en-US"); }

  function renderResult(d) {
    state.design = d;
    var p = d.prefs, lab = p.labels, a = d.analysis || {}, e = d.estimate || {}, q = d.quality || {};
    $("#result-title").textContent = lab.area + ": " + lab.style;
    var meta = ["About " + Number(p.sqft).toLocaleString() + " sq ft", "Budget: " + lab.budget];
    if (lab.features.length) { meta.push(lab.features.join(", ")); }
    $("#result-meta").textContent = meta.join(" · ");

    // Both images are the same size (the worker lines them up), so the
    // slider never rescales anything while you drag. image_size gives the box
    // its shape before the images arrive, so the page doesn't jump.
    var slider = window.YVCompare.init($("#compare"));
    slider.set(50, false);
    slider.show(d.before_url, d.after_url, d.image_size || null);
    var maskImg = $("#compare-mask");
    $("#mask-toggle").hidden = !d.mask_url;
    $("#mask-show").checked = false;
    maskImg.hidden = true;
    if (d.mask_url) { maskImg.src = d.mask_url; }

    var note = $("#quality-note");
    note.hidden = !(q.checked && !q.passed);
    note.textContent = (q.note ? "Our quality check noticed: " + q.note + " " : "This version didn't fully pass our quality check. ") +
      "Try another version for a different take.";

    $("#summary").textContent = a.design_summary || "";
    fillList($("#zones"), a.zones, function (li, z) {
      var strong = document.createElement("strong");
      strong.textContent = z.where.charAt(0).toUpperCase() + z.where.slice(1) + ": ";
      li.appendChild(strong);
      li.appendChild(document.createTextNode(z.design));
    });
    $("#zones-title").hidden = !(a.zones && a.zones.length);
    fillList($("#materials"), a.materials, function (li, t) { li.textContent = t; });
    $("#care").textContent = a.care || "";
    $("#care-title").hidden = !a.care;
    fillList($("#plants"), a.plants, function (li, plant) {
      var strong = document.createElement("strong");
      var look = document.createElement("a");
      look.href = "https://www.google.com/search?q=" + encodeURIComponent("site:calscape.org " + plant.name);
      look.target = "_blank";
      look.rel = "noopener";
      look.title = "Look up " + plant.name + " on Calscape (California Native Plant Society)";
      look.textContent = plant.name;
      strong.appendChild(look);
      li.appendChild(strong);
      if (plant.water) {
        var badge = document.createElement("span");
        badge.className = "water water-" + plant.water.replace(" ", "-");
        badge.textContent = plant.water + " water";
        li.appendChild(document.createTextNode(" "));
        li.appendChild(badge);
      }
      if (plant.why) { li.appendChild(document.createTextNode(" — " + plant.why)); }
    });
    $("#estimate-range").textContent = money(e.low) + " – " + money(e.high);
    $("#estimate-basis").textContent = e.basis ? "Based on " + e.basis + "." : "";
    fillList($("#estimate-parts"), d.estimate_parts, function (li, part) {
      var label = document.createElement("span");
      label.textContent = part.label;
      var val = document.createElement("span");
      val.textContent = money(part.low) + " – " + money(part.high);
      li.appendChild(label);
      li.appendChild(val);
    });
    var note = $("#budget-note");
    note.hidden = !d.prefs.budget_fit;
    if (d.prefs.budget_fit) {
      note.textContent = "Budget version" + ((state.fitChanges || []).length ? ": " + state.fitChanges.join("; ") + "." : ".") +
        (e.over_budget ? " Still over, so the plan suggests what to do first." : " The ballpark now fits your budget.");
    }
    var fit = $("#fit-budget"), left = state.me ? state.me.designs_left_today : 0;
    if (d.prefs.budget_fit) { fit.hidden = true; }
    fit.hidden = !e.over_budget || !!d.prefs.budget_fit;
    if (e.over_budget) {
      $("#fit-budget-btn").textContent = "Redesign this to fit my " + d.prefs.labels.budget + " budget";
      $("#fit-budget-btn").disabled = left <= 0;
      $("#fit-budget-hint").textContent = left > 0
        ? "Makes a new version with lighter choices, such as fewer extras or a smaller change. Uses 1 of today's " + left + " designs."
        : "No designs left today. Come back tomorrow" + (passOffer() ? ", or get the Project Pass for more." : ".");
    }
    var rebate = $("#rebate-line");
    rebate.hidden = !(d.grass_sqft > 0);
    if (d.grass_sqft > 0) {
      rebate.textContent = "";
      rebate.appendChild(document.createTextNode("Replacing about " + Number(d.grass_sqft).toLocaleString() +
        " sq ft of grass? City of Sacramento water customers may get up to " +
        money(Math.min(5000, Math.round(d.grass_sqft * 2.5))) + " back. "));
      var link = document.createElement("a");
      link.href = "/rebate.html";
      link.textContent = "See if you qualify";
      rebate.appendChild(link);
    }
    $("#estimate-note").textContent = e.note || "";
    var budgetLine = $("#budget-line");
    budgetLine.textContent = e.budget && p.budget !== "not_sure"
      ? (e.over_budget ? "Above your budget of " + e.budget + "." : "Within or near your budget of " + e.budget + ".") : "";
    budgetLine.className = "budget-line" + (e.over_budget ? " over" : "");
    $("#phasing").hidden = !a.phasing;
    $("#phasing").textContent = a.phasing ? "Doing it in phases: " + a.phasing : "";

    var left = state.me ? state.me.designs_left_today : 0;
    var guest = !!(state.me && state.me.guest);
    $("#variant-btn").disabled = left <= 0;
    $("#variant-hint").textContent = left > 0 ? "Each new version uses 1 of today's " + left + " remaining designs."
      : guest ? "Save this design below to make more today." : "No designs left today.";
    $("#variant-pass").hidden = guest || left > 0 || !passOffer();
    if (guest && e.over_budget && left <= 0) {
      $("#fit-budget-hint").textContent = "Save this design below to make a budget version today.";
    }
    renderSave(d);
    $("#edit-btn").disabled = !d.photo_id;

    state.shareOpen = false;
    renderShare(d);
    renderPassOffer(d);
    track("result_viewed");

    $("#quote-card").hidden = guest;
    var done = !!d.quote_requested;
    $("#quote-done").hidden = !done;
    $("#quote-form").hidden = true;
    $("#quote-open").hidden = done;
    $("#quote-open").setAttribute("aria-expanded", "false");
    $("#quote-intro").hidden = done;
    $("#quote-form").dataset.designId = d.id;
    showView("result");
  }

  function wireResultActions() {
    $("#variant-btn").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      api("/api/designs/" + state.design.id + "/variant", { method: "POST" }).then(function (r) {
        state.me.designs_left_today = Math.max(0, state.me.designs_left_today - 1);
        window.location.hash = "d=" + r.id;
      }).catch(function (err) {
        $("#variant-hint").textContent = err.message;
        button.disabled = false;
      });
    });
    $("#variant-pass").addEventListener("click", function () { window.location.hash = "pass"; });
    $("#fit-budget-btn").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      $("#fit-budget-hint").textContent = "Starting a version that fits your budget…";
      api("/api/designs/" + state.design.id + "/variant", { method: "POST", body: { fitBudget: true } }).then(function (r) {
        state.fitChanges = r.changes || [];
        state.fitFits = r.fits;
        window.location.hash = "d=" + r.id;
      }).catch(function (err) {
        $("#fit-budget-hint").textContent = err.message;
        button.disabled = false;
      });
    });
    $("#edit-btn").addEventListener("click", function () {
      state.editPrefs = state.design.prefs;
      state.editMaskUrl = state.design.mask_url || null;
      window.location.hash = "p=" + state.design.photo_id;
    });
  }

  // ---------- saving a guest design (ADR-0017) ----------
  function renderSave(d) {
    var guest = !!(state.me && state.me.guest);
    $("#save-card").hidden = !guest;
    if (!guest) { return; }
    var more = Math.max(0, (state.me.signed_in_daily_limit || 3) - (state.me.daily_limit || 1));
    $("#save-more").textContent = more + " more design" + (more === 1 ? "" : "s");
    $("#save-until").textContent = d.expires_at
      ? " (this one on " + new Date(d.expires_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric" }) + ")" : "";
  }

  function wireSave() {
    var form = $("#save-form"), status = $("#save-status");
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var email = form.elements.email.value.trim();
      if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(email)) { return setStatus(status, "Please enter a valid email address.", "error"); }
      var button = $("button[type=submit]", form);
      button.disabled = true;
      setStatus(status, "Sending…");
      api("/api/auth/start", { method: "POST", body: { email: email, agree: true, updates: form.elements.updates.checked } })
        .then(function () {
          setStatus(status, "Check your inbox: the link in our email saves this design to your account and signs you in. " +
            "It can take a minute, and may land in spam.", "ok");
        })
        .catch(function (err) { setStatus(status, err.message, "error"); })
        .then(function () { button.disabled = false; });
    });
  }

  // ---------- share link (ADR-0013) ----------
  function renderShare(d) {
    var card = $("#share-card"), share = d.share, toggle = $("#share-toggle");
    toggle.hidden = !d.shareable || !!(state.me && state.me.guest);
    toggle.textContent = share ? "Shared · manage link" : "Share";
    if (!state.shareOpen || !d.shareable) { card.hidden = true; toggle.setAttribute("aria-expanded", "false"); }
    $("#share-status").textContent = "";
    $("#share-status").className = "form-status";
    $("#share-off").hidden = !!share;
    $("#share-on").hidden = !share;
    $("#share-confirm").checked = false;
    if (!share) { return; }
    var url = share.url;
    var text = d.prefs.labels.area + " makeover: " + d.prefs.labels.style + " style, Greater Sacramento. Made with YardViz.";
    $("#share-url").value = url;
    $("#share-until").textContent = new Date(share.expires_at * 1000).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
    $("#share-fb").href = "https://www.facebook.com/sharer/sharer.php?u=" + encodeURIComponent(url);
    $("#share-pin").href = "https://www.pinterest.com/pin/create/button/?url=" + encodeURIComponent(url) +
      "&media=" + encodeURIComponent(url + "/pin.jpg") + "&description=" + encodeURIComponent(text);
    $("#share-open").href = url;
    $("#share-native").hidden = !navigator.share;
  }

  function shareStatus(text, ok) {
    var el = $("#share-status");
    el.textContent = text;
    el.className = "form-status " + (ok ? "ok" : "error");
  }

  function wireShare() {
    $("#share-create").addEventListener("click", function () {
      var button = this;
      if (!$("#share-confirm").checked) { shareStatus("Please tick the box to confirm your photo is OK to share.", false); return; }
      button.disabled = true;
      api("/api/designs/" + state.design.id + "/share", { method: "POST", body: { confirm: true } }).then(function (r) {
        state.design.share = r.share;
        renderShare(state.design);
        shareStatus("Your link is ready.", true);
      }).catch(function (err) { shareStatus(err.message, false); }).then(function () { button.disabled = false; });
    });
    $("#share-copy").addEventListener("click", function () {
      var input = $("#share-url");
      var done = function () { shareStatus("Link copied.", true); };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(input.value).then(done, function () { input.select(); shareStatus("Press Ctrl+C (or Cmd+C) to copy.", true); });
      } else { input.select(); shareStatus("Press Ctrl+C (or Cmd+C) to copy.", true); }
    });
    $("#share-url").addEventListener("focus", function () { this.select(); });
    $("#share-native").addEventListener("click", function () {
      navigator.share({ title: "My yard makeover", text: "See my yard's before and after, made with YardViz.", url: $("#share-url").value })
        .catch(function () {});
    });
    $("#share-stop").addEventListener("click", function () {
      var button = this;
      button.disabled = true;
      api("/api/designs/" + state.design.id + "/unshare", { method: "POST" }).then(function () {
        state.design.share = null;
        renderShare(state.design);
        shareStatus("Sharing is off. The link stops working within 10 minutes.", true);
      }).catch(function (err) { shareStatus(err.message, false); }).then(function () { button.disabled = false; });
    });
  }

  // ---------- Project Pass on the result ----------
  var offerSeen = null;
  function renderPassOffer(d) {
    var pass = (state.me && state.me.pass) || {};
    var offer = passOffer(), card = $("#result-pass"), owned = $("#result-plan");
    card.hidden = !offer;
    owned.hidden = !pass.active_until;
    $("#rp-open").href = "/plan.html#d=" + d.id;
    if (!offer) { return; }
    $(".rp-price").textContent = offer.price;
    $("#rp-btn").textContent = "Unlock my project plan — " + offer.price;
    $(".rp-per-day").textContent = offer.designs_per_day;
    $(".rp-days").textContent = offer.days;
    var rows = $("#rp-rows");
    rows.innerHTML = "";
    var plants = ((d.analysis || {}).plants || []).slice(0, 3);
    plants.forEach(function (p) {
      var tr = document.createElement("tr");
      var name = document.createElement("td");
      name.textContent = p.name;
      tr.appendChild(name);
      tr.appendChild(lockedCell());
      tr.appendChild(lockedCell());
      rows.appendChild(tr);
    });
    for (var i = 0; i < 3; i++) {
      var tr = document.createElement("tr");
      tr.className = "rp-ghost";
      tr.appendChild(lockedCell(true));
      tr.appendChild(lockedCell());
      tr.appendChild(lockedCell());
      rows.appendChild(tr);
    }
    if ("IntersectionObserver" in window) {
      if (offerSeen) { offerSeen.disconnect(); }
      offerSeen = new IntersectionObserver(function (entries) {
        if (entries.some(function (e) { return e.isIntersecting; })) { track("pass_offer_seen"); offerSeen.disconnect(); }
      }, { threshold: 0.4 });
      offerSeen.observe(card);
    } else { track("pass_offer_seen"); }
  }

  function lockedCell(wide) {
    var td = document.createElement("td");
    var bar = document.createElement("span");
    bar.className = "rp-bar" + (wide ? " rp-bar-wide" : "");
    bar.setAttribute("aria-label", "Unlocks with the Project Pass");
    td.appendChild(bar);
    return td;
  }

  // ---------- Project Pass ----------
  // The button asks the API for a Stripe Payment Link tied to a new order, then
  // goes to Stripe. After paying, Stripe sends the homeowner to /pass.html.
  function startCheckout(button, status, card) {
    button.disabled = true;
    if (card) { card.scrollIntoView({ block: "center" }); }
    setStatus(status, "Opening secure checkout…");
    api("/api/pass/checkout", { method: "POST" }).then(function (r) {
      window.location.href = r.url;
    }).catch(function (err) {
      setStatus(status, err.message, "error");
      button.disabled = false;
    });
  }

  function wirePass() {
    $("#sample-btn").addEventListener("click", startSample);
    $("#pass-btn").addEventListener("click", function () { startCheckout($("#pass-btn"), $("#pass-status"), $("#pass-card")); });
    $("#rp-btn").addEventListener("click", function () {
      track("pass_offer_clicked");
      if (state.me && state.me.guest) {
        // The Pass belongs to an account: save the design (and sign in) first.
        setStatus($("#save-status"), "Save your design first. Then you can unlock the project plan from your account.", "");
        $("#save-card").scrollIntoView({ block: "center", behavior: "smooth" });
        $("#save-email").focus({ preventScroll: true });
        return;
      }
      startCheckout($("#rp-btn"), $("#rp-status"), null);
    });
    $("#share-toggle").addEventListener("click", function () {
      state.shareOpen = $("#share-card").hidden;
      $("#share-card").hidden = !state.shareOpen;
      this.setAttribute("aria-expanded", String(state.shareOpen));
      if (state.shareOpen) { $("#share-card").scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    });
    $("#quote-open").addEventListener("click", function () {
      var form = $("#quote-form"), open = form.hidden;
      form.hidden = !open;
      this.setAttribute("aria-expanded", String(open));
      this.textContent = open ? "Hide" : "Get quotes";
      if (open) { form.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    });
    // Coming back from Stripe with the browser's Back button can restore this page
    // from memory, with the button still disabled; reset it.
    window.addEventListener("pageshow", function (event) {
      if (event.persisted) {
        $("#pass-btn").disabled = false;
        setStatus($("#pass-status"), "");
        $("#rp-btn").disabled = false;
        setStatus($("#rp-status"), "");
      }
    });
  }

  // ---------- quotes ----------
  function loadPartners() {
    api("/api/partners").then(function (result) {
      var box = $("#partner-list");
      var partners = result.partners || [];
      box.innerHTML = "";
      var match = $("#quote-form").elements.matchMe;
      if (!partners.length) {
        match.checked = true;
        $("#match-label").hidden = true;
        var p = document.createElement("p");
        p.className = "hint";
        p.textContent = "We'll introduce you to up to three licensed (CSLB C-27) landscapers who serve your area.";
        box.appendChild(p);
        return;
      }
      var title = document.createElement("p");
      title.innerHTML = "<strong>Pick up to three landscapers</strong>";
      box.appendChild(title);
      partners.forEach(function (partner) {
        var label = document.createElement("label");
        label.className = "partner";
        var input = document.createElement("input");
        input.type = "checkbox"; input.name = "partner"; input.value = partner.id;
        var text = document.createElement("span");
        text.textContent = partner.name + (partner.cities ? " · " + partner.cities : "") + (partner.license ? " · CSLB #" + partner.license : "");
        label.appendChild(input); label.appendChild(text);
        box.appendChild(label);
      });
    }).catch(function () { /* partners are optional */ });
  }

  function wireQuoteForm() {
    var form = $("#quote-form");
    form.addEventListener("change", function (event) {
      if (event.target.name === "partner" && $$("input[name=partner]:checked", form).length > 3) {
        event.target.checked = false;
        setStatus($(".form-status", form), "You can pick up to three.", "error");
      }
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var statusEl = $(".form-status", form);
      var f = form.elements;
      var body = {
        name: f.name.value.trim(), phone: f.phone.value.trim(), zip: f.zip.value.trim(),
        timeline: f.timeline.value, notes: f.notes.value.trim(),
        partnerIds: $$("input[name=partner]:checked", form).map(function (c) { return c.value; }),
        matchMe: f.matchMe.checked, consent: f.consent.checked
      };
      if (!body.name) { return setStatus(statusEl, "Please enter your name.", "error"); }
      if (!/^\d{5}$/.test(body.zip)) { return setStatus(statusEl, "Please enter a 5-digit ZIP code.", "error"); }
      if (!body.partnerIds.length && !body.matchMe) { return setStatus(statusEl, "Pick a landscaper, or ask us to match you.", "error"); }
      if (!body.consent) { return setStatus(statusEl, "Please agree to share your request with the landscapers.", "error"); }
      var button = $("button[type=submit]", form);
      button.disabled = true;
      setStatus(statusEl, "Sending…");
      api("/api/designs/" + form.dataset.designId + "/quote", { method: "POST", body: body }).then(function () {
        form.hidden = true;
        $("#quote-done").hidden = false;
        $("#quote-open").hidden = true;
        $("#quote-intro").hidden = true;
      }).catch(function (err) {
        setStatus(statusEl, err.message, "error");
      }).then(function () { button.disabled = false; });
    });
  }

  $("#step-photo input[type=file]").addEventListener("change", function () {
    if (this.files[0]) { $("#photo-tips").open = false; onPhotoChosen(this.files[0]); }
  });
  wireCover();
  wireDesignForm();
  wireResultActions();
  wireShare();
  wireQuoteForm();
  wirePass();
  wireSave();
  wireArea();
  loadPartners();
  start();
})();
