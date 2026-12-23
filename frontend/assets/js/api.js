/* RupeePulse API client — attaches JWT, normalises errors. */
(function () {
  const API_BASE = (window.RP_API_BASE || "") + "/api";

  function token() {
    return localStorage.getItem("rp_token");
  }

  async function request(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    const t = token();
    if (t) headers["Authorization"] = "Bearer " + t;
    const res = await fetch(API_BASE + path, { ...options, headers });
    if (res.status === 401 && !path.startsWith("/auth/")) {
      localStorage.removeItem("rp_token");
      window.location.href = "login.html";
      throw new Error("unauthorized");
    }
    if (res.status === 204) return null;
    const body = await res.json().catch(() => null);
    if (!res.ok) {
      const msg = (body && (body.detail || body.message)) || `HTTP ${res.status}`;
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return body;
  }

  window.RP = {
    api: {
      get: (p) => request(p),
      post: (p, data) => request(p, { method: "POST", body: data ? JSON.stringify(data) : undefined }),
      put: (p, data) => request(p, { method: "PUT", body: JSON.stringify(data) }),
      patch: (p, data) => request(p, { method: "PATCH", body: JSON.stringify(data) }),
      del: (p) => request(p, { method: "DELETE" }),
    },
    token,
  };
})();
