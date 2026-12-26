/* Dashboard: live profile summary, advisor panel, donut, wallets, today's txns. */
(function () {
  if (!localStorage.getItem("rp_token")) { window.location.href = "login.html"; return; }

  const main = RP.initShell({
    active: "dashboard",
    title: "Spending Dashboard & Advisor",
    subtitle: "Mail-synced · live profile builds as emails are processed",
    headerExtra: `<button type="button" id="syncMailBtn" class="btn btn--ghost btn--sm"><span class="ms" aria-hidden="true">sync</span> Sync mail</button>`,
  });
  if (!main) return;

  const fmt = RP.anim.formatINR;
  const state = { categories: [], summary: null, rollover: null };

  main.innerHTML = `
    <div class="grid-12">
      <section class="col-7 card" style="display:flex;flex-direction:column;gap:20px;">
        <div class="notice" style="border-color:var(--jungle-outline-variant);">
          <span class="ms" aria-hidden="true" style="color:var(--jungle-primary);">info</span>
          <p style="margin:0;font-size:14px;" id="greeting">Loading your financial profile…</p>
          <span class="chip chip--accent" style="margin-left:auto;">Advisor Active</span>
        </div>

        <div>
          <p class="hint" style="margin:0 0 8px;">Quick questions</p>
          <div class="chips" id="advisorChips"></div>
        </div>

        <div class="advisor-response" id="advisorResponse">
          <div class="advisor-response__head">
            <span class="advisor-response__label">Spending investigation</span>
            <span class="mono" id="advisorDelta" style="font-size:14px;font-weight:600;color:var(--jungle-secondary);"></span>
          </div>
          <p id="advisorHeadline" style="margin:0;font-size:14px;line-height:1.6;">
            Ask a question below — answers are computed live from your verified spending, budgets, and bills.
          </p>
          <div class="delta-grid" id="advisorBreakdown"></div>
        </div>

        <div class="card--flat" style="padding:20px;border:1px solid var(--jungle-outline-variant);border-radius:var(--radius);background:var(--jungle-surface-lowest);">
          <div class="card__head">
            <h3 style="font-size:14px;font-weight:600;margin:0;" id="donutTitle">This month spending breakdown</h3>
            <span class="mono text-xs" id="donutTotal"></span>
          </div>
          <div class="grid-12" style="align-items:center;">
            <div style="display:flex;justify-content:center;" id="donutWrap"></div>
            <div id="donutLegend" style="display:flex;flex-direction:column;gap:10px;"></div>
          </div>
        </div>

        <form id="advisorForm" class="advisor-form">
          <input id="advisorInput" type="text" placeholder="Ask anything">
          <button type="submit" class="icon-btn" aria-label="Send question"><span class="ms" aria-hidden="true">send</span></button>
        </form>
      </section>

      <aside class="col-5" style="display:flex;flex-direction:column;gap:20px;">
        <article class="card">
          <div class="card__head">
            <h2>Savings Schedule Pace</h2>
            <span class="chip" id="paceChip">–</span>
          </div>
          <div class="flex items-center gap-4">
            <div style="position:relative;width:80px;height:80px;flex-shrink:0;display:flex;align-items:center;justify-content:center;">
              <svg viewBox="0 0 36 36" style="width:100%;height:100%;transform:rotate(-90deg);" aria-hidden="true">
                <circle cx="18" cy="18" r="15" fill="none" stroke="#E7E1D8" stroke-width="3.5"></circle>
                <circle id="paceRing" cx="18" cy="18" r="15" fill="none" stroke="#C88A4B" stroke-width="3.5" stroke-linecap="round" stroke-dasharray="0 94"></circle>
              </svg>
              <span class="mono" id="pacePct" style="position:absolute;font-size:14px;font-weight:700;color:var(--jungle-primary);"></span>
            </div>
            <div style="flex:1;display:flex;flex-direction:column;gap:8px;">
              <p class="text-xs" style="color:var(--jungle-on-surface-variant);margin:0;">
                Projected <span class="mono" id="projSaved">–</span> vs <span class="mono" id="goalLabel">–</span> goal.
              </p>
              <div class="flex" style="flex-wrap:wrap;gap:6px;" id="goalBtns"></div>
            </div>
          </div>
        </article>

        <article class="card">
          <div class="card__head">
            <h2>Quick Overview &amp; Wallets</h2>
            <span class="text-xs" id="ovMonth" style="color:var(--jungle-on-surface-variant);"></span>
          </div>
          <div class="bar bar--thin" style="margin-bottom:16px;display:flex;" id="walletBar"></div>
          <div class="stat-grid" id="walletStats" style="grid-template-columns:repeat(3,1fr);"></div>
        </article>

        <article class="card">
          <div class="card__head">
            <h2>This Month's Transactions</h2>
            <span class="chip chip--warn" id="editLeftChip">1 edit per transaction</span>
          </div>
          <p class="sub" style="margin-top:-8px;">Full month so far · recurring bills tagged · today's items editable once</p>
          <div class="tx-list" id="todayList"><p class="hint">Loading…</p></div>
        </article>
      </aside>
    </div>`;

  /* ---------- data ---------- */
  async function load() {
    const [summary, today, rollover, goal, income] = await Promise.all([
      RP.api.get("/profile/summary"),
      RP.api.get("/transactions?preset=this_month&page_size=100"),
      RP.api.get("/budgets/rollover"),
      RP.api.get("/savings/goal"),
      RP.api.get("/income"),
    ]);
    state.summary = summary;
    state.rollover = rollover;
    state.goal = goal;
    state.income = income;
    renderAll(today);
  }

  function renderAll(today) {
    state.today = today;
    renderGreeting();
    renderAdvisor();
    renderDonut();
    renderPace();
    renderWallets();
    renderToday(today);
  }

  function renderGreeting() {
    const s = state.summary;
    const user = JSON.parse(localStorage.getItem("rp_user") || "{}");
    const name = user.display_name || "there";
    const status = (s && s.profile_status) || "INITIAL";
    const el = document.getElementById("greeting");
    if (!s || !s.transaction_count) {
      el.innerHTML = status === "SYNCING"
        ? `Hey ${name}, your profile is <strong>SYNCING</strong> — mail sync is running; transactions appear here as they're found.`
        : `Hey ${name}, your profile is <strong>${escapeHtml(status)}</strong> — connect a Gmail account in Profile to start discovering transactions.`;
      return;
    }
    el.innerHTML = `Hey ${name}, ${s.month} so far: <strong class="mono">${fmt(s.total_expense)}</strong> spent across <strong class="mono">${s.transaction_count}</strong> transactions.`;
    const amtEl = el.querySelector(".mono");
    if (amtEl) RP.anim.animateNumber(amtEl, s.total_expense, { prefix: "₹" });
  }

  const CHIPS = [
    ["Why did I spend more this month?", "trending_up"],
    ["What if I reduce food expenses by 20%?", "restaurant"],
    ["What if I save ₹100 every day?", "savings"],
    ["Can I afford a purchase next month?", "shopping_bag"],
  ];

  function renderAdvisor() {
    const wrap = document.getElementById("advisorChips");
    wrap.innerHTML = "";
    CHIPS.forEach(([q, ic]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "advisor-chip";
      b.innerHTML = `<span class="ms" aria-hidden="true">${ic}</span>${q}`;
      b.addEventListener("click", () => {
        const input = document.getElementById("advisorInput");
        input.value = q;
        document.getElementById("advisorForm").requestSubmit();
      });
      wrap.appendChild(b);
    });
  }

  document.getElementById("advisorForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("advisorInput");
    const q = input.value.trim();
    if (!q) return;
    const headline = document.getElementById("advisorHeadline");
    const delta = document.getElementById("advisorDelta");
    const breakdown = document.getElementById("advisorBreakdown");
    headline.textContent = "Thinking…";
    delta.textContent = "";
    breakdown.innerHTML = "";
    input.value = "";
    try {
      const res = await RP.api.post("/advisor/ask", { question: q });
      headline.textContent = res.answer || "No answer.";
      delta.textContent = res.delta || "";
      (res.breakdown || []).forEach((row) => {
        const d = document.createElement("div");
        d.style.cssText = "display:flex;justify-content:space-between;font-size:13px;padding:4px 0;border-bottom:1px solid var(--jungle-outline-variant);";
        d.innerHTML = `<span>${escapeHtml(row.label)}</span><span class="mono">${escapeHtml(row.amount)}</span>`;
        breakdown.appendChild(d);
      });
    } catch (err) {
      headline.textContent = "Advisor unavailable: " + err.message;
    }
  });

  const CAT_COLORS = ["#2B140E", "#C88A4B", "#6E735E", "#4A2218", "#565A48", "#8F5720"];

  function renderDonut() {
    const s = state.summary;
    const wrap = document.getElementById("donutWrap");
    const legend = document.getElementById("donutLegend");
    document.getElementById("donutTotal").textContent = s ? `Total: ${fmt(s.total_expense)}` : "";
    wrap.innerHTML = ""; legend.innerHTML = "";
    if (!s || !s.spending_by_category.length) {
      wrap.innerHTML = `<div class="empty-state"><span class="ms" aria-hidden="true">pie_chart</span>No spending discovered yet</div>`;
      return;
    }
    const cats = s.spending_by_category.filter((c) => Number(c.spent) > 0);
    const total = cats.reduce((a, c) => a + Number(c.spent), 0) || 1;
    // SVG donut, circumference = 2πr with r=14 in 36-viewBox → ~88
    const C = 88;
    let offset = 0;
    let svg = `<svg viewBox="0 0 36 36" style="width:176px;height:176px;transform:rotate(-90deg);" aria-label="Spending breakdown">`;
    svg += `<circle cx="18" cy="18" r="14" fill="none" stroke="#E7E1D8" stroke-width="4.5"></circle>`;
    cats.forEach((c, i) => {
      const pct = Number(c.spent) / total;
      const len = pct * C;
      svg += `<circle cx="18" cy="18" r="14" fill="none" stroke="${CAT_COLORS[i % CAT_COLORS.length]}" stroke-width="4.5" stroke-dasharray="${len.toFixed(1)} ${C}" stroke-dashoffset="${(-offset).toFixed(1)}"></circle>`;
      offset += len;
      const row = document.createElement("div");
      row.style.cssText = "display:flex;align-items:center;justify-content:space-between;font-size:14px;";
      row.innerHTML = `<span style="display:flex;align-items:center;gap:8px;"><span style="width:10px;height:10px;border-radius:50%;background:${CAT_COLORS[i % CAT_COLORS.length]};display:inline-block;"></span>${escapeHtml(c.category)}</span><span class="mono">${fmt(c.spent)}</span>`;
      legend.appendChild(row);
    });
    svg += `</svg>`;
    wrap.innerHTML = `<div style="position:relative;width:176px;height:176px;display:flex;align-items:center;justify-content:center;">
      ${svg}
      <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;">
        <span class="mono" id="donutCenterTotal" style="font-size:16px;font-weight:700;">${fmt(s.total_expense)}</span>
        <span class="text-xs" style="color:var(--jungle-on-surface-variant);">Spent ${s.month}</span>
      </div></div>`;
    RP.anim.animateNumber(document.getElementById("donutCenterTotal"), s.total_expense, { prefix: "₹" });
  }

  function renderPace() {
    const g = state.goal;
    if (!g) return;
    const goal = Number(g.monthly_target) || 0;
    const proj = Number(g.projected_savings) || 0;
    const pct = goal > 0 ? Math.min(999, Math.round((proj / goal) * 100)) : (proj > 0 ? 999 : 0);
    document.getElementById("pacePct").textContent = goal > 0 ? pct + "%" : "–";
    const C = 94;
    document.getElementById("paceRing").setAttribute("stroke-dasharray", `${Math.min(pct, 100) / 100 * C} ${C}`);
    document.getElementById("projSaved").textContent = fmt(proj);
    document.getElementById("goalLabel").textContent = fmt(goal);
    const chip = document.getElementById("paceChip");
    const diff = proj - goal;
    chip.textContent = diff >= 0 ? `+${fmt(diff)} vs goal` : `${fmt(diff)} vs goal`;
    chip.className = "chip " + (diff >= 0 ? "chip--accent" : "chip--warn");

    const wrap = document.getElementById("goalBtns");
    wrap.innerHTML = "";
    [0, 3000, 6000, 9000].forEach((v) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "goal-btn" + (Number(g.monthly_target) === v ? " active" : "");
      b.textContent = fmt(v);
      b.addEventListener("click", async () => {
        const updated = await RP.api.put("/savings/goal", { monthly_target: v });
        state.goal = updated;
        renderPace();
      });
      wrap.appendChild(b);
    });
  }

  function renderWallets() {
    const s = state.summary;
    const bar = document.getElementById("walletBar");
    const stats = document.getElementById("walletStats");
    document.getElementById("ovMonth").textContent = s ? s.month : "";
    bar.innerHTML = ""; stats.innerHTML = "";
    if (!s) return;

    const bankAccounts = (s.accounts || []).filter((a) => a.account_type !== "wallet");
    const wallets = (s.accounts || []).filter((a) => a.account_type === "wallet");
    const bankTotal = bankAccounts.reduce((a, x) => a + (Number(x.latest_balance) || 0), 0);
    const walletTotal = wallets.reduce((a, x) => a + (Number(x.latest_balance) || 0), 0);
    const grand = bankTotal + walletTotal;

    if (grand > 0) {
      const bw = (bankTotal / grand) * 100, ww = (walletTotal / grand) * 100;
      bar.innerHTML = `<div style="width:${bw}%;background:var(--jungle-primary);"></div><div style="width:${ww}%;background:var(--jungle-secondary);"></div>`;
    } else {
      bar.innerHTML = `<div style="width:100%;background:var(--jungle-surface-high);"></div>`;
    }

    const income = state.income ? Number(state.income.confirmed_monthly_income || state.income.estimated_monthly_income) || 0 : 0;
    const safeToday = income > 0 && s.days_left_in_month ? Math.max(0, Math.round((income - Number(s.total_expense) - Number(s.savings_goal)) / s.days_left_in_month)) : null;

    stats.innerHTML = `
      <div><p class="stat__label">Bank Pool</p><p class="mono stat__value" id="wBank" style="font-size:14px;">${fmt(bankTotal)}</p><p class="text-xs" style="color:var(--jungle-primary);margin:2px 0 0;">${bankAccounts.length ? bankAccounts.map((a) => escapeHtml(a.name)).join(", ") : "No accounts"}</p></div>
      <div><p class="stat__label">Wallets</p><p class="mono stat__value" id="wWallet" style="font-size:14px;">${fmt(walletTotal)}</p><p class="text-xs" style="color:var(--jungle-secondary);margin:2px 0 0;">${wallets.length ? "Standalone" : "None"}</p></div>
      <div><p class="stat__label">Safe Today</p><p class="mono stat__value stat__value--primary" id="wSafe" style="font-size:14px;">${safeToday === null ? "–" : fmt(safeToday)}</p><p class="text-xs" style="color:var(--jungle-on-surface-variant);margin:2px 0 0;">${s.days_left_in_month} days left</p></div>`;
    RP.anim.animateNumber(document.getElementById("wBank"), bankTotal, { prefix: "₹" });
    RP.anim.animateNumber(document.getElementById("wWallet"), walletTotal, { prefix: "₹" });
    if (safeToday !== null) RP.anim.animateNumber(document.getElementById("wSafe"), safeToday, { prefix: "₹" });
  }

  function renderToday(today) {
    const list = document.getElementById("todayList");
    list.innerHTML = "";
    const items = (today && today.items) || [];
    if (!items.length) {
      list.innerHTML = `<div class="empty-state"><span class="ms" aria-hidden="true">receipt</span>No transactions discovered yet this month.<br><span class="hint">Connect Gmail in Profile and run a sync — or check Transactions → All for older history.</span></div>`;
      return;
    }
    state.categories = [];
    // fetch categories once
    RP.api.get("/transactions/categories").then((c) => { state.categories = c.categories || []; }).catch(() => {});

    items.forEach((t) => list.appendChild(txRow(t)));
  }

  function txRow(t) {
    const row = document.createElement("div");
    row.className = "tx-row";
    const debit = t.direction === "debit";
    const isBill = !!t.is_bill;
    const canEdit = t.txn_date === new Date().toISOString().slice(0, 10) && !t.correction_used;
    const meta = [t.txn_time, t.payment_app_name || t.financial_account_name, t.payment_method]
      .filter(Boolean).join(" · ");

    row.innerHTML = `
      <div class="tx-row__main">
        <p class="tx-row__title">${escapeHtml(t.merchant || t.description || "Transaction")}
          ${isBill ? `<span class="tag tag--bill">Recurring</span>` : ""}
          ${t.correction_used ? `<span class="tag">Locked</span>` : ""}
        </p>
        <p class="tx-row__meta">${escapeHtml(meta || "—")}</p>
      </div>
      <div class="tx-row__side">
        ${canEdit ? `<select class="select input--sm tx-cat" aria-label="Category"></select>` : `<span class="tag">${escapeHtml(t.category)}</span>`}
        <span class="amt ${debit ? "amt--debit" : "amt--credit"}">${debit ? "-" : "+"}${fmt(t.amount)}</span>
      </div>`;

    const sel = row.querySelector(".tx-cat");
    if (sel) {
      const cats = state.categories.length ? state.categories : ["Food","Travel","Shopping","Bills","Subscriptions","Education","Healthcare","Entertainment","Rent","Transfers","Income","Other"];
      cats.forEach((c) => {
        const o = document.createElement("option");
        o.value = c; o.textContent = c; o.selected = c === t.category;
        sel.appendChild(o);
      });
      sel.addEventListener("change", async () => {
        sel.disabled = true;
        try {
          const updated = await RP.api.patch(`/transactions/${t.id}/category`, { category: sel.value });
          row.querySelector(".tx-row__title").insertAdjacentHTML("beforeend", `<span class="tag">Locked</span>`);
          sel.replaceWith(Object.assign(document.createElement("span"), { className: "tag", textContent: updated.category }));
          load(); // refresh summaries
        } catch (err) {
          alert(err.message);
          sel.disabled = false;
        }
      });
    }
    return row;
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  document.getElementById("syncMailBtn").addEventListener("click", async () => {
    const btn = document.getElementById("syncMailBtn");
    btn.disabled = true;
    try {
      const accounts = await RP.api.get("/gmail/accounts");
      const connected = (accounts || []).filter((a) => a.oauth_connected);
      if (!connected.length) {
        alert("No Gmail account connected yet — go to Profile → Synced Emails → Connect with Google.");
        return;
      }
      const acc = connected.find((a) => a.is_primary) || connected[0];
      const res = await RP.api.post(`/gmail/accounts/${acc.id}/sync`);
      alert(`Sync started for ${acc.email_address} (${res.mode}). Watch Profile → Synced Emails for progress.`);
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  /* ---------- SSE: live updates when sync/mutations happen ---------- */
  if (window.RP.subscribeEvents) {
    RP.subscribeEvents({
      onEvent(type) {
        if (type === "transactions_updated" || type === "sync_completed" || type === "sync_failed") {
          load().catch(() => {});
        }
      },
    });
  }
  if (window.RP.subscribeProfile) {
    RP.subscribeProfile((snap) => {
      // Cheap repaint of summary-driven panels without refetching lists.
      if (snap && typeof snap === "object") {
        state.summary = snap;
        renderGreeting();
        renderDonut();
        renderWallets();
      }
    });
  }

  load().catch((err) => {
    document.getElementById("greeting").textContent = "Couldn't load profile: " + err.message;
  });
})();
