// Guest status refresh (SPEC R4, R8, R9; A12, A24, A26): every 3 seconds,
// re-fetch this request's room page (a GET, so the request is never sent again)
// and copy the status text and pill colour into #status. When the status is
// Done, swap in the server's #rating block (the stars) and stop.
// Never builds HTML from strings.
(function () {
  "use strict";
  var REFRESH_MS = 3000;
  var busy = false;
  var timer = null;
  var sent = document.getElementById("sent");
  // The page for this request, from the server; not location.href, which may
  // be the rating URL after a rejected rating.
  var pollUrl = sent && sent.getAttribute("data-poll-url");

  function stop() {
    clearInterval(timer);
  }

  function refresh() {
    if (busy) return;  // never overlap a slow poll with the next one
    busy = true;
    fetch(pollUrl, { cache: "no-store", credentials: "same-origin" })
      .then(function (resp) { return resp.ok ? resp.text() : null; })
      .then(function (text) {
        if (!text) return;
        var doc = new DOMParser().parseFromString(text, "text/html");
        var fresh = doc.getElementById("status");
        var current = document.getElementById("status");
        if (!fresh || !current) { stop(); return; }
        current.textContent = fresh.textContent;
        // The pill around #status carries the colour (amber Waiting,
        // blue In progress, green Done).
        current.parentNode.className = fresh.parentNode.className;
        if (fresh.textContent.trim() === "Done") {
          var freshRating = doc.getElementById("rating");
          var currentRating = document.getElementById("rating");
          if (freshRating && currentRating) {
            currentRating.replaceWith(document.importNode(freshRating, true));
          }
          stop();
        }
      })
      .catch(function () { /* network error: keep the status, retry next tick */ })
      .then(function () { busy = false; });
  }

  if (pollUrl) timer = setInterval(refresh, REFRESH_MS);
})();
