/* Transactions & Rollover: full payment history with server-side
   sorting + filtering, today's one-edit categories, category rollover. */
(function () {
  if (!localStorage.getItem("rp_token")) { window.location.href = "login.html"; return; }

  const main = RP.initShell({
    active: "transactions",
    title: "Transactions, Cadence & Category Rollover",
    subtitle: "Every receipt, bills included — sort and filter the complete payment history",
    headerExtra: `<div class="seg" id="presetSeg">
      <button data-preset="all" class="active">All</button>
      <button data-preset="today">Today</button>
      <button data-preset="yesterday">Yesterday</button>
      <button data-preset="this_week">This week</button>
      <button data-preset="last_week">Last week</button>
      <button data-preset="this_month">This month</button>
      <button data-preset="last_month">Last month</button>
      <button data-preset="this_year">This year</button>
    </div>`,
  });
  if (!main) return;

  const fmt = RP.anim.formatINR;
  const state = {
    preset: "all", sort: "date", order: "desc", page: 1, pageSize: 50,
    category: "", direction: "", q: "", categories: [], apps: [], total: 0,
  };

  main.innerHTML = `
    <div class="grid-12">
      <section class="col-8 card">
        <div class="card__head">
          <h2 id="ledgerTitle">Payment history</h2>
          <span class="chip chip--warn">1 edit per transaction, today only</span>
        </div>

        <div class="flex" style="flex-wrap:wrap;gap:8px;margin-bottom:16px;">
          <select id="fCategory" class="select input--sm"><option value="">All categories</option></select>
          <select id="fDirection" class="select input--sm">
            <option value="">Debit &amp; credit</option><option value="debit">Debits</option><option value="credit">Credits</option>
          </select>
          <select id="fApp" class="select input--sm"><option value="">All apps</option></select>
          <input id="fSearch" class="input input--sm" style="min-width:140px;" placeholder="Search merchant…">
          <input type="date" id="dateFrom" class="input input--sm" title="From date (custom range)">
          <input type="date" id="dateTo" class="input input--sm" title="To date (custom range)">
          <select id="fSort" class="select input--sm">
            <option value="date">Sort: Date</option><option value="amount">Sort: Amount</option>
            <option value="category">Sort: Category</option><option value="merchant">Sort: Merchant</option>
            <option value="type">Sort: Type</option><option value="app">Sort: App</option>
          </select>
          <select id="fOrder" class="select input--sm">
            <option value="desc">Newest / high first</option><option value="asc">Oldest / low first</option>
          </select>
        </div>

        <div class="table-wrap">
          <table class="tx-table">
            <thead><tr>
              <th>Date</th><th>Merchant</th><th>Category</th><th>App</th><th>Type</th><th style="text-align:right;">Amount</th>
            </tr></thead>
            <tbody id="txBody"><tr><td colspan="6" class="empty-state">Loading…</td></tr></tbody>
          </table>
        </div>
        <div class="pager">
          <span class="text-xs" id="pageInfo"></span>
          <button class="btn btn--ghost btn--sm" id="prevPage">← Prev</button>
          <button class="btn btn--ghost btn--sm" id="nextPage">Next →</button>
        </div>
      </section>

      <aside class="col-4 card">
        <div class="card__head"><h2>Live Category Rollover</h2><span class="chip">This month</span></div>
        <p class="sub">Overspending is flagged here — reallocation from Other requires your explicit approval, never automatic.</p>
        <div style="display:flex;flex-direction:column;gap:12px;" id="rolloverList"><p class="hint">Loading…</p></div>
      </aside>
    </div>`;

  /* ---------- controls ---------- */
  document.getElementById("presetSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-preset]");
    if (!b) return;
    document.querySelectorAll("#presetSeg button").forEach((x) => x.classList.toggle("active", x === b));
    state.preset = b.dataset.preset;
    state.page = 1;
    load();
  });
  document.getElementById("fCategory").addEventListener("change", (e) => { state.category = e.target.value; state.page = 1; load(); });
  document.getElementById("fDirection").addEventListener("change", (e) => { state.direction = e.target.value; state.page = 1; load(); });
  document.getElementById("fApp").addEventListener("change", (e) => { state.app = e.target.value; state.page = 1; load(); });
  document.getElementById("fSort").addEventListener("change", (e) => { state.sort = e.target.value; load(); });
  document.getElementById("fOrder").addEventListener("change", (e) => { state.order = e.target.value; load(); });
  let searchTimer;
  document.getElementById("fSearch").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.q = e.target.value; state.page = 1; load(); }, 350);
  });
  ["dateFrom", "dateTo"].forEach((id) =>
    document.getElementById(id).addEventListener("change", () => { state.page = 1; load(); }));
  document.getElementById("prevPage").addEventListener("click", () => { if (state.page > 1) { state.page--; load(); } });
  document.getElementById("nextPage").addEventListener("click", () => {
    if (state.page * state.pageSize < state.total) { state.page++; load(); }
  });

  async function initFilters() {
    const [cats, apps] = await Promise.all([
      RP.api.get("/transactions/categories"),
      RP.api.get("/accounts/apps"),
    ]);
    state.categories = cats.categories || [];
    state.apps = apps || [];
    const catSel = document.getElementById("fCategory");
    state.categories.forEach((c) => {
      const o = document.createElement("option"); o.value = c; o.textContent = c; catSel.appendChild(o);
    });
    const appSel = document.getElementById("fApp");
    state.apps.forEach((a) => {
      const o = document.createElement("option"); o.value = a.id; o.textContent = a.name; appSel.appendChild(o);
    });
  }

  async function load() {
    const params = new URLSearchParams({
      preset: state.preset, sort: state.sort, order: state.order,
      page: state.page, page_size: state.pageSize,
    });
    if (state.category) params.set("category", state.category);
    if (state.direction) params.set("direction", state.direction);
    if (state.app) params.set("payment_app_id", state.app);
    if (state.q) params.set("q", state.q);
    // custom range support
    const df = document.getElementById("dateFrom")?.value;
    const dt = document.getElementById("dateTo")?.value;
    if (df) params.set("date_from", df);
    if (dt) params.set("date_to", dt);
    if (df || dt || state.preset === "all") params.delete("preset");

    const [data, rollover] = await Promise.all([
      RP.api.get("/transactions?" + params.toString()),
      RP.api.get("/budgets/rollover"),
    ]);
    state.total = data.total;
    renderTable(data.items || []);
    renderRollover(rollover.categories || {});
  }

  function renderTable(items) {
    const body = document.getElementById("txBody");
    document.getElementById("pageInfo").textContent =
      `${state.total} transaction${state.total === 1 ? "" : "s"} · page ${state.page}`;
    document.getElementById("ledgerTitle").textContent =
      `Payment history · ${presetLabel()}`;
    if (!items.length) {
      body.innerHTML = `<tr><td colspan="6"><div class="empty-state"><span class="ms" aria-hidden="true">receipt</span>No transactions for this selection.</div></td></tr>`;
      return;
    }
    body.innerHTML = "";
    const todayStr = new Date().toISOString().slice(0, 10);
    items.forEach((t) => {
      const tr = document.createElement("tr");
      const debit = t.direction === "debit";
      const canEdit = t.txn_date === todayStr && !t.correction_used;
      tr.innerHTML = `
        <td class="mono text-xs">${escapeHtml(t.txn_date)}${t.txn_time ? " " + escapeHtml(t.txn_time) : ""}</td>
        <td><strong>${escapeHtml(t.merchant || t.description || "Transaction")}</strong>
            ${t.is_bill ? ` <span class="tag tag--bill">Bill</span>` : ""}
            ${t.recurring_payment_name ? `<div class="text-xs" style="color:var(--jungle-on-surface-variant);">${escapeHtml(t.recurring_payment_name)}</div>` : ""}
            <div class="text-xs" style="color:var(--jungle-on-surface-variant);">${escapeHtml(t.transaction_ref || "")}</div></td>
        <td>${canEdit
          ? `<select class="select input--sm tx-cat" data-id="${t.id}"></select>`
          : `<span class="tag">${escapeHtml(t.category)}</span>${t.correction_used ? ` <span class="tag">Locked</span>` : ""}`}</td>
        <td class="text-xs">${escapeHtml(t.payment_app_name || t.financial_account_name || "—")}</td>
        <td class="text-xs">${debit ? "Debit" : "Credit"}${t.status && t.status !== "confirmed" ? ` · ${escapeHtml(t.status)}` : ""}</td>
        <td class="amt ${debit ? "amt--debit" : "amt--credit"}" style="text-align:right;">${debit ? "-" : "+"}${fmt(t.amount)}</td>`;
      const sel = tr.querySelector(".tx-cat");
      if (sel) {
        state.categories.forEach((c) => {
          const o = document.createElement("option");
          o.value = c; o.textContent = c; o.selected = c === t.category;
          sel.appendChild(o);
        });
        sel.addEventListener("change", async () => {
          sel.disabled = true;
          try {
            await RP.api.patch(`/transactions/${t.id}/category`, { category: sel.value });
            load();
          } catch (err) { alert(err.message); sel.disabled = false; }
        });
      }
      body.appendChild(tr);
    });
  }

  function presetLabel() {
    return { today: "Today", yesterday: "Yesterday", this_week: "This week", last_week: "Last week",
      this_month: "This month", last_month: "Last month", this_year: "This year" }[state.preset] || "All";
  }

  function renderRollover(cats) {
    const list = document.getElementById("rolloverList");
    list.innerHTML = "";
    const entries = Object.entries(cats);
    if (!entries.length) {
      list.innerHTML = `<p class="hint">Set category budgets in a later phase to see rollover here.</p>`;
      return;
    }
    entries.forEach(([cat, info]) => {
      const pct = info.budget > 0 ? Math.min(100, (Number(info.spent) / Number(info.budget)) * 100) : 0;
      const over = Number(info.overspent) > 0;
      const div = document.createElement("div");
      div.style.cssText = "padding:14px;border-radius:8px;background:var(--jungle-surface-lowest);border:1px solid var(--jungle-outline-variant);";
      div.innerHTML = `
        <div class="flex justify-between" style="font-size:14px;margin-bottom:6px;">
          <span style="font-weight:500;">${escapeHtml(cat)}</span>
          <span class="mono ${over ? "" : ""}" style="font-size:12px;color:${over ? "var(--jungle-secondary)" : "var(--jungle-primary)"};">${over ? `+${fmt(info.overspent)} over` : fmt(info.remaining) + " left"}</span>
        </div>
        <div class="bar"><div class="bar__fill ${over ? "bar__fill--secondary" : "bar__fill--primary"}" style="width:${pct}%"></div></div>
        <p class="text-xs" style="color:var(--jungle-on-surface-variant);margin:6px 0 0;">${fmt(info.spent)} spent of ${fmt(info.budget)}${over ? " — cover from Other manually" : ""}</p>`;
      list.appendChild(div);
    });
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  initFilters().then(load).catch((err) => {
    document.getElementById("txBody").innerHTML = `<tr><td colspan="6" class="empty-state">Failed to load: ${escapeHtml(err.message)}</td></tr>`;
  });
})();
