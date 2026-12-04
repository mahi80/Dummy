// Small page behaviours. Everything else is plain HTML and HTMX.
(function () {
  "use strict";
  var notice = document.getElementById("offline");

  function show(text) {
    if (!notice) return;
    notice.textContent = text;
    notice.hidden = false;
  }

  // The server cannot be reached, or a fragment failed: say so, and clear it once a
  // request goes through again. Polling fragments keep trying on their own.
  document.body.addEventListener("htmx:sendError", function () {
    show("Cannot reach the server. Trying again.");
  });
  document.body.addEventListener("htmx:responseError", function (event) {
    var status = event.detail.xhr ? event.detail.xhr.status : 0;
    show(status === 403
      ? "This page has gone stale. Reload it to carry on."
      : "The last update failed on the server. Trying again.");
  });
  document.body.addEventListener("htmx:afterOnLoad", function () {
    if (notice) notice.hidden = true;
  });

  // A form marked data-reset empties itself once its request has gone through.
  document.body.addEventListener("htmx:afterRequest", function (event) {
    var form = event.target;
    if (event.detail.successful && form.matches && form.matches("form[data-reset]")) form.reset();
  });

  // In a chat, bring a new message into view. Leave the page alone otherwise.
  var seen = null;
  document.body.addEventListener("htmx:afterSwap", function () {
    var live = document.getElementById("chat-live");
    if (!live) return;
    var count = live.getAttribute("data-messages");
    if (seen !== null && count !== seen) {
      var last = live.querySelector(".thread li:last-child");
      if (last) last.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    seen = count;
  });
})();
