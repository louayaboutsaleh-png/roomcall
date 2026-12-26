// Guest status refresh (SPEC R4, R8; A12, A24): every 3 seconds, re-fetch this page
// (a GET, so the request is never sent again) and copy the status text into
// #status. Stops once the status is Done. Never builds HTML from strings.
(function () {
  "use strict";
  var REFRESH_MS = 3000;
  var busy = false;
  var timer = null;

  function stop() {
    clearInterval(timer);
  }

  function refresh() {
    if (busy) return;  // never overlap a slow poll with the next one
    busy = true;
    fetch(location.href, { cache: "no-store", credentials: "same-origin" })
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
        if (fresh.textContent.trim() === "Done") stop();
      })
      .catch(function () { /* network error: keep the status, retry next tick */ })
      .then(function () { busy = false; });
  }

  timer = setInterval(refresh, REFRESH_MS);
})();
