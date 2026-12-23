/* Shared app shell: sidebar + header + main mount, matching the Stitch jungle UI. */
(function () {
  const ICONS = {
    dashboard: "dashboard", schedule: "event_repeat", transactions: "receipt_long",
    profile: "manage_accounts", advisor: "auto_awesome", rollover: "swap_horiz",
    mail: "mail", logout: "logout", eco: "eco", sync: "sync",
  };

  function icon(name, cls = "ms") {
    return `<span class="${cls}" aria-hidden="true">${ICONS[name] || name}</span>`;
  }

  function navLink(href, id, label, ic) {
    return `<a href="${href}" data-nav="${id}">${icon(ic)}<span>${label}</span></a>`;
  }

  /**
   * initShell({ active, title, subtitle, headerExtra })
   * Replaces #shell content with sidebar + header + <main id="page-root">.
   * Returns the main element for the page script to fill.
   */
  window.RP = window.RP || {};
  window.RP.initShell = function ({ active = "", title = "", subtitle = "", headerExtra = "" } = {}) {
    const shell = document.getElementById("shell");
    if (!shell) return null;

    const user = JSON.parse(localStorage.getItem("rp_user") || "null");
    const initials = (user?.display_name || user?.email || "?")
      .split(/[\s@]+/).filter(Boolean).slice(0, 2).map((s) => s[0].toUpperCase()).join("");

    shell.innerHTML = `
      <div class="shell">
        <aside class="sidebar">
          <div class="sidebar__top">
            <div class="sidebar__brand">
              <a class="brand" href="dashboard.html">
                <span class="brand__mark">${icon("eco")}</span>
                <span class="brand__name">RupeePulse</span>
              </a>
              <span class="live-pill">Live</span>
            </div>
            <nav class="nav" aria-label="General">
              <p class="nav__label">General</p>
              ${navLink("dashboard.html", "dashboard", "Dashboard", "dashboard")}
              ${navLink("schedule.html", "schedule", "Savings Schedule", "schedule")}
              ${navLink("transactions.html", "transactions", "Transactions &amp; Rollover", "transactions")}
              ${navLink("profile.html", "profile", "Profile, Wallets &amp; Bills", "profile")}
            </nav>
            <nav class="nav" aria-label="Insights">
              <p class="nav__label">AI &amp; Insights</p>
              ${navLink("dashboard.html#advisor", "advisor", "Advisory Chat", "advisor")}
              ${navLink("transactions.html", "rollover", "Category Rollover", "rollover")}
            </nav>
          </div>
          <div class="sidebar__bottom">
            <a href="profile.html#emails">${icon("mail")}<span>Synced Emails</span><span class="sidebar__count" id="email-count">–</span></a>
            <a href="#" id="signout">${icon("logout")}<span>Sign out</span></a>
          </div>
        </aside>
        <div class="main-col">
          <header class="page-header">
            <div>
              <h1>${title}</h1>
              ${subtitle ? `<p>${subtitle}</p>` : ""}
            </div>
            <div class="flex items-center gap-3">${headerExtra}
              <div class="flex items-center gap-2">
                <span class="inline-flex items-center justify-center w-9 h-9 rounded-full" style="background:var(--jungle-primary);color:var(--jungle-on-primary);font-weight:600;font-size:13px;">${initials || "?"}</span>
                <div class="hidden-sm" style="display:none;">
                  <p style="font-size:13px;font-weight:600;margin:0;" id="hdr-name">${user?.display_name || ""}</p>
                  <p class="mono" style="font-size:11px;color:var(--jungle-on-surface-variant);margin:0;" id="hdr-income"></p>
                </div>
              </div>
            </div>
          </header>
          <main class="page-body" id="page-root"></main>
        </div>
      </div>`;

    document.querySelectorAll(".nav a").forEach((a) => {
      if (a.dataset.nav === active) a.classList.add("active");
    });
    document.getElementById("signout").addEventListener("click", (e) => {
      e.preventDefault();
      localStorage.removeItem("rp_token");
      localStorage.removeItem("rp_user");
      window.location.href = "login.html";
    });

    // Live email count badge
    if (window.RP.api) {
      RP.api.get("/gmail/accounts").then((accs) => {
        const el = document.getElementById("email-count");
        if (el) el.textContent = Array.isArray(accs) ? accs.length : "0";
      }).catch(() => {});
    }
    return document.getElementById("page-root");
  };
})();
