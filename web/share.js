// Share page buttons (pages under /s/, rendered by the API; see sharing.py).
(function () {
  "use strict";
  var copy = document.querySelector(".sh-copy");
  var native = document.querySelector(".sh-native");
  var status = document.querySelector(".sh-status");
  if (!copy) { return; }
  var url = copy.getAttribute("data-url");

  function say(text) { status.textContent = text; }

  copy.addEventListener("click", function () {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(function () { say("Link copied."); }, function () { window.prompt("Copy this link:", url); });
    } else {
      window.prompt("Copy this link:", url);
    }
  });

  if (navigator.share) {
    native.hidden = false;
    native.addEventListener("click", function () {
      navigator.share({ title: document.title, text: "See this yard's before and after, made with YardViz.", url: url }).catch(function () {});
    });
  }
})();
