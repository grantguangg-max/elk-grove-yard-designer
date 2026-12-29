// v28.9: signing out in one tab reloads the other open YardViz tabs, so none keeps showing the account (ADR-0054).
// The time of the last sign-out is the only thing stored.
(function () {
  "use strict";
  var KEY = "yv_signed_out";
  function last() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function forgetChat() { try { sessionStorage.removeItem("yv_chat"); } catch (e) { /* ignore */ } }
  var atLoad = last();

  function check() {
    var now = last();
    if (now === atLoad) { return; }
    atLoad = now;
    forgetChat();
    window.location.reload();
  }
  window.addEventListener("storage", function (event) { if (event.key === KEY) { check(); } });
  document.addEventListener("visibilitychange", function () { if (!document.hidden) { check(); } });
  window.addEventListener("pageshow", check);   // also a page that the Back button restored from memory

  // Called by the tab that signs out; it goes to the home page itself.
  window.YVSignedOut = function () {
    atLoad = String(Date.now());
    try { localStorage.setItem(KEY, atLoad); } catch (e) { /* ignore */ }
    forgetChat();
  };
})();
