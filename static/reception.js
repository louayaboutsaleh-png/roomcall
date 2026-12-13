// Reception auto-refresh (SPEC R3, A8): every 3 seconds, re-fetch this page and
// swap in only the open-request list. The server escapes all notes; this script
// never builds HTML from strings and never reads the staff key.
(function () {
  "use strict";
  var REFRESH_MS = 3000;
  var busy = false;

  function refresh() {
    if (busy) return;  // never overlap a slow poll with the next one
    busy = true;
    fetch(location.href, { cache: "no-store", credentials: "same-origin" })
      .then(function (resp) {
        if (resp.status === 403) {
          // Key no longer valid: reload to show "Access denied" and stop polling.
          location.reload();
          return null;
        }
        return resp.ok ? resp.text() : null;
      })
      .then(function (text) {
        if (!text) return;
        var doc = new DOMParser().parseFromString(text, "text/html");
        var fresh = doc.getElementById("open-requests");
        var current = document.getElementById("open-requests");
        if (fresh && current) {
          current.replaceWith(document.importNode(fresh, true));
        }
      })
      .catch(function () { /* network error: keep the list, retry next tick */ })
      .then(function () { busy = false; });
  }

  setInterval(refresh, REFRESH_MS);
})();
