/* RupeePulse API client + helpers. Same-origin when served by FastAPI. */
const RP = (() => {
  const TOKEN_KEY = 'rp_token';
  const USER_KEY = 'rp_user';

  function token() { return localStorage.getItem(TOKEN_KEY); }
  function user() {
    try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null'); }
    catch (e) { return null; }
  }
  function saveSession(t, u) {
    localStorage.setItem(TOKEN_KEY, t);
    localStorage.setItem(USER_KEY, JSON.stringify(u));
  }
  function clearSession() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  }
  function loginRedirect() {
    clearSession();
    window.location.href = 'login.html';
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
    const t = token();
    if (t) headers['Authorization'] = 'Bearer ' + t;
    const res = await fetch('/api' + path, Object.assign({}, opts, { headers }));
    if (res.status === 401) {
      if (opts.redirectOn401 !== false) loginRedirect();
      throw new Error('unauthorized');
    }
    if (!res.ok) {
      let detail = res.statusText;
      try { detail = (await res.json()).detail || detail; } catch (e) {}
      throw new Error(detail);
    }
    if (res.status === 204) return null;
    return res.json();
  }

  const inrFmt = new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR',
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  function inr(n) {
    return inrFmt.format(Number(n || 0));
  }
  function inrSigned(n) {
    const v = Number(n || 0);
    return (v < 0 ? '-' : '+') + inrFmt.format(Math.abs(v));
  }
  function fmtDate(d) {
    if (!d) return '';
    const dt = new Date(d);
    return dt.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) +
      ' · ' + dt.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
  }

  /* Simple odometer-style animation for numeric text (respect reduced motion). */
  function animateValue(el, to, formatter) {
    if (!el) return;
    const fmt = formatter || inr;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const from = parseFloat(el.dataset.value || '0') || 0;
    el.dataset.value = String(to);
    if (reduced || from === to) { el.textContent = fmt(to); return; }
    const start = performance.now(), dur = 600;
    function tick(now) {
      const p = Math.min(1, (now - start) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(from + (to - from) * eased);
      if (p < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  function connectEvents(onEvent) {
    const t = token();
    if (!t) return null;
    const es = new EventSource('/api/sync/stream?token=' + encodeURIComponent(t));
    es.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data);
        if (msg.event === 'snapshot') onEvent('snapshot', msg.data);
        else onEvent(msg.event, msg.data);
      } catch (err) {}
    };
    return es;
  }

  function requireAuth() {
    if (!token()) { loginRedirect(); return false; }
    return true;
  }

  function logout() {
    clearSession();
    try {
      if (window.firebase && firebase.auth) firebase.auth().signOut().catch(() => {});
    } catch (e) {}
    window.location.href = 'login.html';
  }

  // Any <a data-logout> signs out properly (clears session + Firebase) instead of
  // just navigating to login.html with the token still stored.
  document.addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('a[data-logout]');
    if (a) { e.preventDefault(); logout(); }
  });

  return { token, user, saveSession, clearSession, loginRedirect, logout, api, inr, inrSigned, fmtDate, animateValue, connectEvents, requireAuth };
})();
