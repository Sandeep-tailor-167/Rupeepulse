/* Savings Schedule: goal setter, safe-to-spend, upcoming bills, rollover. */
(function () {
  if (!localStorage.getItem("rp_token")) { window.location.href = "login.html"; return; }

  const main = RP.initShell({
    active: "schedule",
    title: "Savings Schedule & Future Payments",
    subtitle: "Auto-calculated from income, upcoming bills, and live spending",
    headerExtra: `<span class="chip chip--accent" id="paceChip">–</span>`,
  });
  if (!main) return;

  const fmt = RP.anim.formatINR;
  const state = { goal: null, summary: null, income: null, bills: [], rollover: {} };

  main.innerHTML = `
    <div class="grid-12">
      <section class="col-7" style="display:flex;flex-direction:column;gap:24px;">
        <article class="card">
          <div class="card__head">
            <div>
              <h2>Monthly Savings Target</h2>
              <p class="sub" style="margin:0;">Set any goal (₹0 is allowed) — your daily budget updates immediately</p>
            </div>
            <span class="chip" id="daysLeft">–</span>
          </div>
          <div class="flex" style="flex-wrap:wrap;gap:12px;align-items:center;">
            <div class="field" style="flex-direction:row;align-items:center;gap:8px;">
              <label for="goalInput">Goal (₹)</label>
              <input id="goalInput" type="number" min="0" class="input input--mono" style="width:130px;">
            </div>
            <div class="flex" style="flex-wrap:wrap;gap:6px;" id="goalPresets"></div>
            <button class="btn btn--primary btn--sm" id="saveGoal">Save goal</button>
          </div>
          <hr class="divider">
          <div class="stat-grid">
            <div class="stat"><p class="stat__label">Confirmed Income</p><p class="mono stat__value" id="stIncome">–</p></div>
            <div class="stat"><p class="stat__label">Scheduled Bills</p><p class="mono stat__value stat__value--error" id="stBills">–</p></div>
            <div class="stat"><p class="stat__label">Spent So Far</p><p class="mono stat__value" id="stSpent">–</p></div>
            <div class="stat stat--highlight"><p class="stat__label">Safe Today</p><p class="mono stat__value stat__value--primary" id="stSafe">–</p></div>
          </div>
        </article>

        <article class="card">
          <div class="card__head">
            <div>
              <h2>Upcoming Scheduled Payments</h2>
              <p class="sub" style="margin:0;">Confirmed bills reserved before calculating safe-to-spend</p>
            </div>
            <a href="profile.html" class="btn--link">Edit bills</a>
          </div>
          <div class="tx-list" id="billsList"><p class="hint">Loading…</p></div>
        </article>
      </section>

      <aside class="col-5" style="display:flex;flex-direction:column;gap:24px;">
        <article class="card">
          <div class="card__head"><h2>Category Schedule &amp; Rollover</h2><span class="chip">Live</span></div>
          <p class="sub">Overspending is flagged; moving budget between categories needs your approval.</p>
          <div style="display:flex;flex-direction:column;gap:12px;" id="rolloverList"></div>
        </article>
        <article class="card">
          <h2>How safe-to-spend is calculated</h2>
          <p class="hint" style="line-height:1.7;">
            (Confirmed income − spending so far − bills due this month − savings goal) ÷ days left in month.
            Figures come from Python services, never guessed.
          </p>
        </article>
      </aside>
    </div>`;

  async function load() {
    const [goal, summary, income, bills, rollover] = await Promise.all([
      RP.api.get("/savings/goal"),
      RP.api.get("/profile/summary"),
      RP.api.get("/income"),
      RP.api.get("/subscriptions?status=confirmed"),
      RP.api.get("/budgets/rollover"),
    ]);
    state.goal = goal; state.summary = summary; state.income = income;
    state.bills = bills || []; state.rollover = rollover.categories || {};
    render();
  }

  function render() {
    const g = state.goal, s = state.summary, inc = state.income;
    const goalAmt = Number(g.monthly_target) || 0;
    const proj = Number(g.projected_savings) || 0;
    const daysLeft = g.days_left_in_month || s?.days_left_in_month || 0;
    const income = Number(inc?.confirmed_monthly_income || 0) || Number(inc?.estimated_monthly_income || 0) || 0;

    document.getElementById("goalInput").value = goalAmt;
    document.getElementById("daysLeft").textContent = `${daysLeft} days left`;
    document.getElementById("stIncome").textContent = fmt(income);
    document.getElementById("stSpent").textContent = fmt(s?.total_expense || 0);
    document.getElementById("stSafe").textContent = daysLeft > 0 ? `${fmt(Math.max(0, proj / daysLeft))}/day` : "–";

    const billsTotal = state.bills
      .filter((b) => b.next_due_date && b.next_due_date.startsWith(s?.month))
      .reduce((a, b) => a + Number(b.amount), 0);
    document.getElementById("stBills").textContent = fmt(billsTotal);

    const diff = proj - goalAmt;
    const chip = document.getElementById("paceChip");
    chip.textContent = goalAmt > 0 ? (diff >= 0 ? `+${fmt(diff)} vs goal` : `${fmt(diff)} vs goal`) : "No goal set";
    chip.className = "chip " + (goalAmt === 0 ? "" : diff >= 0 ? "chip--accent" : "chip--warn");

    // presets
    const presets = document.getElementById("goalPresets");
    presets.innerHTML = "";
    [0, 3000, 6000, 9000].forEach((v) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "goal-btn" + (goalAmt === v ? " active" : "");
      b.textContent = fmt(v);
      b.addEventListener("click", () => { document.getElementById("goalInput").value = v; });
      presets.appendChild(b);
    });

    // bills list
    const list = document.getElementById("billsList");
    list.innerHTML = "";
    const upcoming = state.bills
      .filter((b) => b.status === "confirmed" && b.next_due_date)
      .sort((a, b) => a.next_due_date.localeCompare(b.next_due_date));
    if (!upcoming.length) {
      list.innerHTML = `<div class="empty-state"><span class="ms" aria-hidden="true">event_repeat</span>No confirmed upcoming bills.<br><span class="hint">Add bills in Profile → Bills &amp; Subscriptions.</span></div>`;
    } else {
      upcoming.slice(0, 20).forEach((b) => {
        const row = document.createElement("div");
        row.className = "tx-row";
        row.innerHTML = `
          <div class="tx-row__main">
            <p class="tx-row__title">${escapeHtml(b.next_due_date)} · ${escapeHtml(b.name)}
              ${b.is_planned_expense ? `<span class="tag">Planned</span>` : ""}</p>
            <p class="tx-row__meta">${escapeHtml(b.frequency)} · ${escapeHtml(b.category)}</p>
          </div>
          <span class="amt amt--debit">-${fmt(b.amount)}</span>`;
        list.appendChild(row);
      });
    }

    // rollover
    const rl = document.getElementById("rolloverList");
    rl.innerHTML = "";
    const entries = Object.entries(state.rollover);
    if (!entries.length) {
      rl.innerHTML = `<p class="hint">No category budgets set yet.</p>`;
    }
    entries.forEach(([cat, info]) => {
      const pct = info.budget > 0 ? Math.min(100, (Number(info.spent) / Number(info.budget)) * 100) : 0;
      const over = Number(info.overspent) > 0;
      const div = document.createElement("div");
      div.style.cssText = "padding:14px;border-radius:8px;background:var(--jungle-surface-lowest);border:1px solid var(--jungle-outline-variant);";
      div.innerHTML = `
        <div class="flex justify-between" style="font-size:14px;margin-bottom:6px;">
          <span style="font-weight:500;">${escapeHtml(cat)}</span>
          <span class="mono" style="font-size:12px;color:${over ? "var(--jungle-secondary)" : "var(--jungle-primary)"};">${over ? `+${fmt(info.overspent)} over` : fmt(info.remaining) + " left"}</span>
        </div>
        <div class="bar"><div class="bar__fill ${over ? "bar__fill--secondary" : "bar__fill--primary"}" style="width:${pct}%"></div></div>
        <p class="text-xs" style="color:var(--jungle-on-surface-variant);margin:6px 0 0;">${fmt(info.spent)} spent of ${fmt(info.budget)}</p>`;
      rl.appendChild(div);
    });
  }

  document.getElementById("saveGoal").addEventListener("click", async () => {
    const v = Number(document.getElementById("goalInput").value);
    if (isNaN(v) || v < 0) return;
    state.goal = await RP.api.put("/savings/goal", { monthly_target: v });
    render();
  });

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  load().catch((err) => {
    document.getElementById("billsList").innerHTML = `<div class="empty-state">Failed to load: ${escapeHtml(err.message)}</div>`;
  });
})();
