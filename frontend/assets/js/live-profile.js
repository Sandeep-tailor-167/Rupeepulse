/* SSE client for live profile updates (snapshot + events). */
(function () {
  window.RP = window.RP || {};

  /**
   * subscribeProfile(onUpdate) -> EventSource
   * onUpdate receives parsed profile snapshot objects.
   */
  window.RP.subscribeProfile = function (onUpdate) {
    const token = localStorage.getItem("rp_token");
    if (!token) return null;
    // EventSource cannot set headers; token passed via query for the dev build.
    const es = new EventSource(`/api/events/profile?token=${encodeURIComponent(token)}`);
    es.addEventListener("profile_updated", (e) => {
      try { onUpdate(JSON.parse(e.data)); } catch (_) {}
    });
    es.onerror = () => { /* browser auto-reconnects */ };
    return es;
  };
})();
