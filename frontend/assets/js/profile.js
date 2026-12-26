/* Profile: income verify, synced emails (with Verified tag), payment apps,
   wallets/balances, bills & subscriptions. */
(function () {
  if (!localStorage.getItem("rp_token")) { window.location.href = "login.html"; return; }

  const main = RP.initShell({
    active: "profile",
    title: "Profile, Wallets & Recurring Bills",
    subtitle: "Manage synced emails, verified income, bank-linked apps, and subscriptions",
    headerExtra: `<span class="chip">Encrypted MySQL Sync</span>`,
  });
  if (!main) return;

  const fmt = RP.anim.formatINR;
  const state = { income: null, emails: [], apps: [], accounts: [], bills: [], cats: [],
                  syncProgress: {} };

  main.innerHTML = `
    <div class="notice" id="verifyBanner" style="display:none;margin-bottom:24px;">
      <span class="ms" aria-hidden="true" style="color:var(--jungle-secondary);">info</span>
      <p style="margin:0;font-size:14px;" id="verifyBannerText"></p>
      <a href="#income-card" class="btn btn--secondary btn--sm" style="margin-left:auto;">Verify now</a>
    </div>

    <div class="grid-12">
      <div class="col-6" style="display:flex;flex-direction:column;gap:24px;">

        <section id="income-card" class="card">
          <div class="card__head">
            <h2>Monthly Income</h2>
            <span class="chip" id="incomeStatus">–</span>
          </div>
          <div class="flex" style="flex-wrap:wrap;gap:12px;align-items:center;">
            <input id="incomeInput" type="number" min="0" class="input input--mono" style="width:160px;" placeholder="₹ amount">
            <button class="btn btn--primary btn--sm" id="addIncome">+ Add source</button>
          </div>
          <p class="hint" id="incomeHint" style="margin-top:8px;"></p>
          <div id="incomeList" style="margin-top:12px;display:flex;flex-direction:column;gap:8px;"></div>
        </section>

        <section class="card" id="emails">
          <div class="card__head">
            <div>
              <h2>Synced Emails</h2>
              <p class="sub" style="margin:0;">Track payment apps across multiple emails without another login</p>
            </div>
          </div>
          <div id="emailList" style="display:flex;flex-direction:column;gap:8px;margin-bottom:12px;"></div>
          <div class="flex" style="gap:8px;flex-wrap:wrap;">
            <button class="btn btn--primary btn--sm" id="connectGmailBtn">
              <span class="ms" aria-hidden="true">mail</span> Connect with Google
            </button>
            <input id="newEmailInput" type="email" class="input" style="flex:1;min-width:180px;" placeholder="Add another email (e.g. work@gmail.com)">
            <button class="btn btn--ghost btn--sm" id="addEmailBtn">+ Add email</button>
          </div>
          <p class="hint" style="margin-top:8px;">Connect a Gmail account to auto-import bank &amp; wallet alerts. Read-only access — RupeePulse never sends or modifies mail.</p>
        </section>

        <section class="card">
          <div class="card__head">
            <div>
              <h2>Payment Apps &amp; Wallets</h2>
              <p class="sub" style="margin:0;">Bank-linked apps share one pool; standalone wallets stay separate</p>
            </div>
          </div>
          <div id="appList" style="display:flex;flex-direction:column;gap:10px;margin-bottom:16px;"></div>
          <div id="accountList" style="display:flex;flex-direction:column;gap:10px;"></div>
          <hr class="divider">
          <div class="flex" style="flex-wrap:wrap;gap:8px;">
            <input id="appNameInput" class="input input--sm" style="width:140px;" placeholder="App name (GPay…)">
            <select id="appAccountSelect" class="select input--sm"></select>
            <label class="text-xs" style="display:flex;align-items:center;gap:6px;">
              <input type="checkbox" id="appBankLinked" checked> Bank-linked
            </label>
            <button class="btn btn--ghost btn--sm" id="addAppBtn">+ Add app</button>
          </div>
          <div class="flex" style="flex-wrap:wrap;gap:8px;margin-top:8px;">
            <input id="faNameInput" class="input input--sm" style="width:140px;" placeholder="Account name">
            <select id="faTypeSelect" class="select input--sm">
              <option value="bank">Bank</option><option value="wallet">Wallet</option>
            </select>
            <input id="faBalInput" type="number" class="input input--sm input--mono" style="width:110px;" placeholder="Balance ₹">
            <button class="btn btn--ghost btn--sm" id="addFaBtn">+ Add account</button>
          </div>
        </section>
      </div>

      <div class="col-6" style="display:flex;flex-direction:column;gap:24px;">
        <section class="card">
          <div class="card__head">
            <div>
              <h2>Bills &amp; Subscriptions</h2>
              <p class="sub" style="margin:0;">Auto-detected candidates appear here; confirm, edit, or remove</p>
            </div>
          </div>
          <div id="billsList" style="display:flex;flex-direction:column;gap:10px;margin-bottom:16px;"></div>
          <div style="border-top:1px solid var(--jungle-outline-variant);padding-top:16px;">
            <p class="text-xs" style="font-weight:600;color:var(--jungle-on-surface-variant);margin:0 0 8px;">ADD BILL / TREAT</p>
            <div class="flex" style="flex-wrap:wrap;gap:8px;">
              <input id="billName" class="input input--sm" style="flex:1;min-width:140px;" placeholder="Bill or treat name">
              <input id="billAmt" type="number" min="0" class="input input--sm input--mono" style="width:100px;" placeholder="₹">
              <select id="billFreq" class="select input--sm">
                <option value="monthly">Monthly</option><option value="weekly">Weekly</option>
                <option value="quarterly">Quarterly</option><option value="yearly">Yearly</option>
                <option value="one_time">One-time</option>
              </select>
              <input id="billDue" type="number" min="1" max="31" class="input input--sm" style="width:80px;" placeholder="Due day">
              <label class="text-xs" style="display:flex;align-items:center;gap:6px;"><input type="checkbox" id="billPlanned"> Planned</label>
              <button class="btn btn--primary btn--sm" id="addBillBtn">+ Add</button>
            </div>
          </div>
        </section>
      </div>
    </div>`;

  /* ================= data ================= */
  async function load() {
    const [income, emails, apps, accounts, bills, cats] = await Promise.all([
      RP.api.get("/income"), RP.api.get("/gmail/accounts"), RP.api.get("/accounts/apps"),
      RP.api.get("/accounts/financial"), RP.api.get("/subscriptions"),
      RP.api.get("/transactions/categories"),
    ]);
    state.income = income; state.emails = emails || []; state.apps = apps || [];
    state.accounts = accounts || []; state.bills = bills || []; state.cats = cats.categories || [];
    renderAll();
  }

  /* ================= income ================= */
  function renderIncome() {
    const inc = state.income;
    const confirmed = Number(inc.confirmed_monthly_income) || 0;
    const estimated = Number(inc.estimated_monthly_income) || 0;
    const total = confirmed || estimated;
    document.getElementById("incomeStatus").textContent = confirmed ? "Confirmed" : estimated ? "Estimated" : "None";
    document.getElementById("incomeInput").value = total || "";
    document.getElementById("incomeHint").textContent =
      `Confirmed ₹${confirmed.toLocaleString("en-IN")} · Estimated ₹${estimated.toLocaleString("en-IN")} — non-income transfers are excluded.`;
    const list = document.getElementById("incomeList");
    list.innerHTML = "";
    (inc.sources || []).forEach((s) => {
      const row = document.createElement("div");
      row.className = "tx-row";
      row.innerHTML = `
        <div class="tx-row__main"><p class="tx-row__title">${escapeHtml(s.name)}</p>
        <p class="tx-row__meta">${escapeHtml(s.frequency)}${s.expected_day ? ` · day ${s.expected_day}` : ""}</p></div>
        <div class="tx-row__side">
          <span class="amt amt--credit">+${fmt(s.amount)}</span>
          <button class="btn btn--ghost btn--sm" data-confirm="${s.id}">${s.is_confirmed ? "Unconfirm" : "Confirm"}</button>
          <button class="btn--danger" data-del="${s.id}">Remove</button>
        </div>`;
      list.appendChild(row);
    });
    if (!(inc.sources || []).length) list.innerHTML = `<p class="hint">No income sources yet — add your salary or earnings above.</p>`;

    const banner = document.getElementById("verifyBanner");
    if (estimated > 0 && confirmed === 0) {
      document.getElementById("verifyBannerText").innerHTML =
        `Detected monthly income of <span class="mono">${fmt(estimated)}</span> is unverified. Confirm a source or set the actual value.`;
      banner.style.display = "flex";
    } else banner.style.display = "none";
  }

  /* ================= emails (Verified tag) ================= */
  function verifyBadge(acc) {
    if (acc.verify_status === "verified") return `<span class="tag tag--verified">Verified</span>`;
    if (acc.verify_status === "failed") return `<span class="tag tag--failed">Verify failed</span>`;
    return `<span class="tag tag--pending">Unverified</span>`;
  }

  function renderEmails() {
    const list = document.getElementById("emailList");
    list.innerHTML = "";
    if (!state.emails.length) {
      list.innerHTML = `<p class="hint">No emails connected yet.</p>`;
      return;
    }
    state.emails.forEach((acc) => {
      const row = document.createElement("div");
      row.className = "tx-row";
      const synced = acc.last_synced_at ? new Date(acc.last_synced_at).toLocaleString() : "never";
      const prog = state.syncProgress[acc.id];
      const statusChip = prog && prog.phase !== "completed" && prog.phase !== "failed"
        ? `<span class="chip">Syncing ${prog.current || 0}/${prog.total || "…"} · ${prog.transactions || 0} txns</span>`
        : (prog && prog.phase === "failed"
          ? `<span class="chip" style="color:var(--jungle-error);">Sync failed</span>`
          : `<span class="chip">${escapeHtml(acc.status)}</span>`);
      row.innerHTML = `
        <div class="tx-row__main">
          <p class="tx-row__title">${escapeHtml(acc.email_address)} ${acc.is_primary ? `<span class="tag">Primary</span>` : ""} ${verifyBadge(acc)}</p>
          <p class="tx-row__meta">${statusChip} · Last sync: ${escapeHtml(synced)}${acc.last_error ? ` · <span style="color:var(--jungle-error);">${escapeHtml(acc.last_error)}</span>` : ""}</p>
        </div>
        <div class="tx-row__side">
          ${acc.oauth_connected ? `<button class="btn btn--ghost btn--sm" data-sync="${acc.id}">Sync now</button>
          <button class="btn btn--ghost btn--sm" data-resync="${acc.id}" title="Re-process all discovered emails with current rules">Re-sync all</button>
          <button class="btn btn--ghost btn--sm" data-verify="${acc.id}">Verify</button>` : `<span class="tag tag--pending">Not connected</span>`}
          <button class="btn--danger" data-delmail="${acc.id}">Disconnect</button>
        </div>`;
      list.appendChild(row);
    });
  }

  /* ================= apps & accounts ================= */
  function renderAppsAccounts() {
    const appList = document.getElementById("appList");
    const accList = document.getElementById("accountList");
    const sel = document.getElementById("appAccountSelect");
    appList.innerHTML = ""; accList.innerHTML = ""; sel.innerHTML = `<option value="">Standalone wallet</option>`;

    state.accounts.forEach((a) => {
      const o = document.createElement("option");
      o.value = a.id; o.textContent = `${a.name} (${a.account_type})`;
      sel.appendChild(o);
    });

    state.accounts.forEach((a) => {
      const row = document.createElement("div");
      row.className = "tx-row";
      row.innerHTML = `
        <div class="tx-row__main">
          <p class="tx-row__title">${escapeHtml(a.name)} <span class="tag">${escapeHtml(a.account_type)}</span></p>
          <p class="tx-row__meta">${a.latest_balance != null ? `Balance ${fmt(a.latest_balance)}${a.balance_as_of ? " as of " + escapeHtml(a.balance_as_of) : ""}${a.balance_is_confirmed ? " · confirmed" : " · estimated"}` : "No balance recorded"}</p>
        </div>
        <div class="tx-row__side">
          <input type="number" class="input input--sm input--mono" style="width:110px;" placeholder="₹ balance" data-bal="${a.id}">
          <button class="btn btn--ghost btn--sm" data-setbal="${a.id}">Set</button>
          <button class="btn--danger" data-delfa="${a.id}">Remove</button>
        </div>`;
      accList.appendChild(row);
    });
    if (!state.accounts.length) accList.innerHTML = `<p class="hint">No financial accounts yet — add a bank or wallet above.</p>`;

    state.apps.forEach((a) => {
      const row = document.createElement("div");
      row.className = "tx-row";
      row.innerHTML = `
        <div class="tx-row__main">
          <p class="tx-row__title">${escapeHtml(a.name)}</p>
          <p class="tx-row__meta">${a.is_bank_linked ? "Bank-linked" : "Standalone"}${a.financial_account_name ? ` · ${escapeHtml(a.financial_account_name)}` : ""}</p>
        </div>
        <button class="btn--danger" data-delapp="${a.id}">Remove</button>`;
      appList.appendChild(row);
    });
    if (!state.apps.length) appList.innerHTML = `<p class="hint">No payment apps yet.</p>`;
  }

  /* ================= bills ================= */
  function renderBills() {
    const list = document.getElementById("billsList");
    list.innerHTML = "";
    if (!state.bills.length) {
      list.innerHTML = `<p class="hint">No bills yet — recurring payments auto-detected from synced emails will appear here as candidates.</p>`;
      return;
    }
    state.bills.forEach((b) => {
      const row = document.createElement("div");
      row.className = "tx-row";
      row.innerHTML = `
        <div class="tx-row__main">
          <p class="tx-row__title">${escapeHtml(b.name)}
            ${b.status === "candidate" ? `<span class="tag tag--pending">Candidate</span>` : `<span class="tag tag--verified">Confirmed</span>`}
            ${b.is_planned_expense ? `<span class="tag">Planned</span>` : ""}</p>
          <p class="tx-row__meta">${escapeHtml(b.frequency)} · ${escapeHtml(b.category)}${b.next_due_date ? ` · due ${escapeHtml(b.next_due_date)}` : ""}${b.due_day ? ` (day ${b.due_day})` : ""}</p>
        </div>
        <div class="tx-row__side">
          <span class="amt">${fmt(b.amount)}</span>
          ${b.status === "candidate" ? `<button class="btn btn--ghost btn--sm" data-confirmbill="${b.id}">Confirm</button>` : ""}
          <button class="btn--danger" data-delbill="${b.id}">Remove</button>
        </div>`;
      list.appendChild(row);
    });
  }

  function renderAll() { renderIncome(); renderEmails(); renderAppsAccounts(); renderBills(); }

  /* ================= events ================= */
  document.getElementById("addIncome").addEventListener("click", async () => {
    const amount = Number(document.getElementById("incomeInput").value);
    if (!amount || amount <= 0) return;
    await RP.api.post("/income", { name: "Monthly income", amount, frequency: "monthly", is_confirmed: false });
    load();
  });
  document.getElementById("incomeList").addEventListener("click", async (e) => {
    const c = e.target.closest("[data-confirm]");
    const d = e.target.closest("[data-del]");
    if (c) { await RP.api.patch(`/income/${c.dataset.confirm}/confirm`); load(); }
    if (d) { await RP.api.del(`/income/${d.dataset.del}`); load(); }
  });

  document.getElementById("connectGmailBtn").addEventListener("click", async () => {
    const btn = document.getElementById("connectGmailBtn");
    btn.disabled = true;
    try {
      const res = await RP.api.get("/gmail/connect");
      window.location.href = res.auth_url;
    } catch (err) {
      alert(err.message);
      btn.disabled = false;
    }
  });

  document.getElementById("addEmailBtn").addEventListener("click", async () => {
    const email = document.getElementById("newEmailInput").value.trim();
    if (!email) return;
    try {
      await RP.api.post("/gmail/accounts", { email_address: email, is_primary: state.emails.length === 0 });
      document.getElementById("newEmailInput").value = "";
      load();
    } catch (err) { alert(err.message); }
  });
  document.getElementById("emailList").addEventListener("click", async (e) => {
    const v = e.target.closest("[data-verify]");
    const d = e.target.closest("[data-delmail]");
    const rs = e.target.closest("[data-resync]");
    const s = e.target.closest("[data-sync]");
    if (rs) {
      if (!confirm("Re-process ALL discovered emails with current rules? Already-stored transactions are kept (deduped); previously-skipped emails get another chance.")) return;
      rs.disabled = true; rs.textContent = "Queuing…";
      try {
        await RP.api.post(`/gmail/accounts/${rs.dataset.resync}/sync?reprocess=true`);
        state.syncProgress[Number(rs.dataset.resync)] = { phase: "queued", current: 0, total: 0, transactions: 0 };
        renderEmails();
      } catch (err) { alert(err.message); renderEmails(); }
      return;
    }
    if (s) {
      s.disabled = true; s.textContent = "Queuing…";
      try {
        const res = await RP.api.post(`/gmail/accounts/${s.dataset.sync}/sync`);
        state.syncProgress[Number(s.dataset.sync)] = { phase: "queued", current: 0, total: 0, transactions: 0 };
        renderEmails();
      } catch (err) { alert(err.message); renderEmails(); }
      return;
    }
    if (v) {
      const btn = v;
      btn.disabled = true; btn.textContent = "Verifying…";
      try {
        const res = await RP.api.post(`/gmail/accounts/${v.dataset.verify}/verify`);
        alert(res.detail);
      } catch (err) { alert(err.message); }
      load();
    }
    if (d) {
      if (!confirm("Disconnect this email? Its transactions remain but sync stops.")) return;
      await RP.api.del(`/gmail/accounts/${d.dataset.delmail}`);
      load();
    }
  });

  document.getElementById("addAppBtn").addEventListener("click", async () => {
    const name = document.getElementById("appNameInput").value.trim();
    if (!name) return;
    const faId = document.getElementById("appAccountSelect").value || null;
    await RP.api.post("/accounts/apps", {
      name, financial_account_id: faId ? Number(faId) : null,
      is_bank_linked: document.getElementById("appBankLinked").checked,
    });
    document.getElementById("appNameInput").value = "";
    load();
  });
  document.getElementById("addFaBtn").addEventListener("click", async () => {
    const name = document.getElementById("faNameInput").value.trim();
    if (!name) return;
    const bal = document.getElementById("faBalInput").value;
    const fa = await RP.api.post("/accounts/financial", {
      name, account_type: document.getElementById("faTypeSelect").value,
    });
    if (bal !== "") {
      await RP.api.post(`/accounts/financial/${fa.id}/balance`, {
        balance: Number(bal), as_of: new Date().toISOString().slice(0, 10),
        is_confirmed: true, source: "user",
      });
    }
    document.getElementById("faNameInput").value = "";
    document.getElementById("faBalInput").value = "";
    load();
  });
  document.getElementById("appList").addEventListener("click", async (e) => {
    const d = e.target.closest("[data-delapp]");
    if (d) { await RP.api.del(`/accounts/apps/${d.dataset.delapp}`); load(); }
  });
  document.getElementById("accountList").addEventListener("click", async (e) => {
    const s = e.target.closest("[data-setbal]");
    const d = e.target.closest("[data-delfa]");
    if (s) {
      const input = document.querySelector(`[data-bal="${s.dataset.setbal}"]`);
      const v = Number(input.value);
      if (!v && v !== 0) return;
      await RP.api.post(`/accounts/financial/${s.dataset.setbal}/balance`, {
        balance: v, as_of: new Date().toISOString().slice(0, 10), is_confirmed: true, source: "user",
      });
      load();
    }
    if (d) { await RP.api.del(`/accounts/financial/${d.dataset.delfa}`); load(); }
  });

  document.getElementById("addBillBtn").addEventListener("click", async () => {
    const name = document.getElementById("billName").value.trim();
    const amount = Number(document.getElementById("billAmt").value);
    if (!name || !amount) return;
    const dueDay = Number(document.getElementById("billDue").value) || null;
    await RP.api.post("/subscriptions", {
      name, amount, frequency: document.getElementById("billFreq").value,
      category: "Bills", due_day: dueDay, status: "confirmed",
      is_planned_expense: document.getElementById("billPlanned").checked,
    });
    document.getElementById("billName").value = "";
    document.getElementById("billAmt").value = "";
    load();
  });
  document.getElementById("billsList").addEventListener("click", async (e) => {
    const c = e.target.closest("[data-confirmbill]");
    const d = e.target.closest("[data-delbill]");
    if (c) { await RP.api.post(`/subscriptions/${c.dataset.confirmbill}/confirm`); load(); }
    if (d) { await RP.api.del(`/subscriptions/${d.dataset.delbill}`); load(); }
  });

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /* ================= SSE: sync progress ================= */
  if (window.RP.subscribeEvents) {
    RP.subscribeEvents({
      onEvent(type, data) {
        if (type === "gmail_sync_progress" && data && data.gmail_account_id) {
          const id = data.gmail_account_id;
          if (data.phase === "completed" || data.phase === "failed") {
            state.syncProgress[id] = data;
            setTimeout(() => { delete state.syncProgress[id]; load(); }, 4000);
          } else {
            state.syncProgress[id] = data;
          }
          renderEmails();
        } else if (type === "transactions_updated") {
          load();
        }
      },
    });
  }

  /* ================= OAuth callback landing ================= */
  const qs = new URLSearchParams(window.location.search);
  if (qs.get("gmail_connected")) {
    history.replaceState(null, "", "profile.html");
    setTimeout(load, 300);
  } else if (qs.get("gmail_error")) {
    alert("Gmail connect failed: " + qs.get("gmail_error"));
    history.replaceState(null, "", "profile.html");
  }

  load().catch((err) => {
    document.getElementById("incomeList").innerHTML = `<p class="hint">Failed to load: ${escapeHtml(err.message)}</p>`;
  });
})();
