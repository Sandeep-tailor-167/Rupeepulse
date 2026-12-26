/* SSE client for live events: profile snapshots + worker events
   (gmail_sync_progress, transactions_updated, ...). */
(function () {
  window.RP = window.RP || {};

  function open() {
    const token = localStorage.getItem("rp_token");
    if (!token) return null;
    // EventSource cannot set headers; token passed via query for the dev build.
    return new EventSource(`/api/events/profile?token=${encodeURIComponent(token)}`);
  }

  /**
   * subscribeProfile(onUpdate) -> EventSource
   * onUpdate receives parsed profile snapshot objects.
   */
  window.RP.subscribeProfile = function (onUpdate) {
    const es = open();
    if (!es) return null;
    es.addEventListener("profile_updated", (e) => {
      try { onUpdate(JSON.parse(e.data)); } catch (_) {}
    });
    es.onerror = () => { /* browser auto-reconnects */ };
    return es;
  };

  /**
   * subscribeEvents({onEvent}) -> EventSource
   * onEvent(type, data) fires for every named SSE event except
   * profile_updated (use subscribeProfile for that).
   */
  window.RP.subscribeEvents = function (handlers = {}) {
    const es = open();
    if (!es) return null;
    const known = ["gmail_sync_progress", "transactions_updated", "sync_completed", "sync_failed"];
    known.forEach((name) => {
      es.addEventListener(name, (e) => {
        try { handlers.onEvent && handlers.onEvent(name, JSON.parse(e.data)); } catch (_) {}
      });
    });
    es.onerror = () => {};
    return es;
  };
})();
