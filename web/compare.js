// Before/after slider, shared by the home page and the design results page.
//
// Why it's smooth:
//  * Both images sit in the same box at the same size (the worker saves them
//    pixel for pixel, align.py), so nothing is rescaled while you drag.
//  * Dragging only moves a clip edge (clip-path) and the line. No element
//    changes size, so the browser never has to lay the page out again.
//  * Moves are batched to one per screen refresh (requestAnimationFrame).
//  * Pointer events work for mouse, pen and touch; on a phone, sideways drags
//    move the slider and up/down still scrolls the page.
//  * A new image is downloaded and decoded before it is swapped in, so it
//    never flashes half-loaded.
//
// Markup:
//   <div class="compare" data-compare>
//     <img class="compare-before"> <img class="compare-after">
//     <div class="compare-line"></div> <div class="compare-handle"></div>
//   </div>
(function () {
  "use strict";

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function loadImage(img, url) {
    // Download and decode off-screen, then swap: no flash, no jump.
    return new Promise(function (resolve, reject) {
      var probe = new Image();
      probe.decoding = "async";
      probe.onload = function () {
        var ready = probe.decode ? probe.decode().catch(function () {}) : Promise.resolve();
        ready.then(function () {
          img.src = url;
          resolve({ width: probe.naturalWidth, height: probe.naturalHeight });
        });
      };
      probe.onerror = reject;
      probe.src = url;
    });
  }

  function init(root) {
    if (root._compare) return root._compare;
    var before = root.querySelector(".compare-before");
    var after = root.querySelector(".compare-after");
    var handle = root.querySelector(".compare-handle");
    var pos = Number(root.getAttribute("data-start")) || 50;
    var frame = 0;
    var dragging = false;

    handle.setAttribute("role", "slider");
    handle.setAttribute("tabindex", "0");
    handle.setAttribute("aria-label", "Before and after: drag or use the arrow keys");
    handle.setAttribute("aria-valuemin", "0");
    handle.setAttribute("aria-valuemax", "100");

    function paint() {
      frame = 0;
      root.style.setProperty("--pos", pos + "%");
      handle.setAttribute("aria-valuenow", String(Math.round(pos)));
      handle.setAttribute("aria-valuetext", Math.round(pos) + "% before");
    }

    function set(value, animate) {
      pos = Math.max(0, Math.min(100, value));
      root.classList.toggle("is-animating", Boolean(animate) && !reduceMotion);
      if (!frame) frame = requestAnimationFrame(paint);
    }

    function fromPointer(event) {
      var box = root.getBoundingClientRect();
      return ((event.clientX - box.left) / box.width) * 100;
    }

    root.addEventListener("pointerdown", function (event) {
      if (event.button !== undefined && event.button !== 0) return;
      dragging = true;
      root.classList.add("is-dragging");
      root.setPointerCapture(event.pointerId);
      // A click somewhere else glides there; a drag on the line follows the finger.
      var nearLine = Math.abs(fromPointer(event) - pos) < 4;
      set(fromPointer(event), !nearLine);
    });
    root.addEventListener("pointermove", function (event) {
      if (!dragging) return;
      set(fromPointer(event), false);
    });
    function stop(event) {
      if (!dragging) return;
      dragging = false;
      root.classList.remove("is-dragging");
      if (root.hasPointerCapture && root.hasPointerCapture(event.pointerId)) root.releasePointerCapture(event.pointerId);
    }
    root.addEventListener("pointerup", stop);
    root.addEventListener("pointercancel", stop);
    root.addEventListener("dragstart", function (event) { event.preventDefault(); });

    handle.addEventListener("keydown", function (event) {
      var step = event.shiftKey ? 10 : 2;
      var next = { ArrowLeft: pos - step, ArrowDown: pos - step, ArrowRight: pos + step, ArrowUp: pos + step,
                   Home: 0, End: 100, PageDown: pos - 10, PageUp: pos + 10 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      set(next, true);
    });

    function setShape(width, height) {
      if (width && height) root.style.aspectRatio = width + " / " + height;
    }

    var api = {
      set: set,
      setShape: setShape,
      // Load both images, then show them together. size: [width, height] if known,
      // so the box has the right shape before anything downloads (no page jump).
      show: function (beforeUrl, afterUrl, size) {
        if (size) setShape(size[0], size[1]);
        root.classList.add("is-loading");
        root.classList.remove("no-before");
        var jobs = [loadImage(after, afterUrl)];
        if (beforeUrl) jobs.push(loadImage(before, beforeUrl).catch(function () {
          root.classList.add("no-before");  // older designs: the photo may have expired
        }));
        else root.classList.add("no-before");
        return Promise.all(jobs).then(function (sizes) {
          if (!size) setShape(sizes[0].width, sizes[0].height);
          root.classList.remove("is-loading");
        });
      },
      setAfter: function (url) {
        root.classList.add("is-swapping");
        return loadImage(after, url).then(function () { root.classList.remove("is-swapping"); });
      },
      hint: function () {
        // A one-off nudge so people see it moves.
        if (reduceMotion || root._hinted) return;
        root._hinted = true;
        var start = pos;
        setTimeout(function () { set(start + 12, true); }, 200);
        setTimeout(function () { set(start - 8, true); }, 750);
        setTimeout(function () { set(start, true); }, 1300);
      }
    };
    set(pos, false);
    root._compare = api;
    return api;
  }

  window.YVCompare = { init: init };
  document.querySelectorAll("[data-compare]").forEach(init);
})();
