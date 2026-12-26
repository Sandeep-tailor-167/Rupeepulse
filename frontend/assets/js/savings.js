/* Savings schedule: real figures from profile summary, bills, income and planned expenses. */
(function () {
  if (!RP.requireAuth()) return;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => { const d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; };

  const CATEGORIES = ['Food', 'Travel', 'Shopping', 'Bills', 'Subscriptions', 'Education',
    'Healthcare', 'Entertainment', 'Rent', 'Transfers', 'Income', 'Other'];

  async function loadBudgetsAndGoals() {
    let budgets, budgetSummary, goals, goalSummary, cats;
    try {
      [budgets, budgetSummary, goals, goalSummary, cats] = await Promise.all([
        RP.api('/budgets'), RP.api('/budgets/summary'),
        RP.api('/goals'), RP.api('/goals/summary'),
        RP.api('/transactions/categories').catch(() => null),
      ]);
    } catch (e) { return; }

    const catList = (cats && cats.categories) || CATEGORIES;
    const sel = $('budgetCatInput');
    if (sel && !sel.options.length) {
      sel.innerHTML = catList.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
    }
    const summaryByCat = {};
    (budgetSummary.categories || []).forEach(c => summaryByCat[c.category] = c);

    const bl = $('budgetList');
    if (bl) {
      bl.innerHTML = budgets.length ? budgets.map(b => {
        const s = summaryByCat[b.category] || { spent: 0, remaining: b.amount, pct_used: 0, daily_allowance: 0 };
        const pct = Math.min(100, s.pct_used || 0);
        const barColor = s.over_budget ? 'bg-jungle-error' : pct > 85 ? 'bg-jungle-secondary' : 'bg-jungle-primary';
        return `<div class="p-3 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div class="flex justify-between text-sm mb-1.5">
            <span class="font-medium text-jungle-on-surface">${esc(b.category)}</span>
            <span class="font-mono text-xs ${s.over_budget ? 'text-jungle-error' : 'text-jungle-on-surface-variant'} tabular-nums">
              ${RP.inr(s.spent)} / ${RP.inr(b.amount)}${s.over_budget ? ' · over' : ''}
            </span>
          </div>
          <div class="w-full h-2 rounded-full bg-jungle-surface-high overflow-hidden mb-1">
            <div class="h-full ${barColor}" style="width:${pct}%"></div>
          </div>
          <p class="text-[10px] text-jungle-on-surface-variant">${RP.inr(Math.max(0, s.remaining))} left · ~${RP.inr(s.daily_allowance)}/day safe</p>
        </div>`;
      }).join('') : '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No budgets set yet.</p>';
    }

    const gl = $('goalList');
    if (gl) {
      gl.innerHTML = goals.length ? goals.map(g => {
        const s = (goalSummary || []).find(x => x.id === g.id) || {};
        const pct = Math.min(100, s.pct || 0);
        const track = s.on_track === true ? '<span class="text-jungle-primary">on track</span>'
          : s.on_track === false ? '<span class="text-jungle-error">behind pace</span>' : '';
        return `<div class="p-3 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div class="flex justify-between text-sm mb-1">
            <span class="font-medium text-jungle-on-surface">${esc(g.name)} ${g.is_completed ? '✓' : ''}</span>
            <span class="font-mono text-xs text-jungle-on-surface-variant tabular-nums">${RP.inr(g.current_saved)} / ${RP.inr(g.target_amount)}</span>
          </div>
          <div class="w-full h-2 rounded-full bg-jungle-surface-high overflow-hidden mb-1">
            <div class="h-full bg-jungle-secondary" style="width:${pct}%"></div>
          </div>
          <div class="flex justify-between items-center">
            <p class="text-[10px] text-jungle-on-surface-variant">
              ${s.months_left != null ? s.months_left + ' months left' : ''}
              ${s.needed_per_month != null ? ' · need ' + RP.inr(s.needed_per_month) + '/mo' : ''}
              ${track ? ' · ' + track : ''}
            </p>
            <button type="button" data-del-goal="${g.id}" class="text-[10px] text-jungle-error hover:underline">remove</button>
          </div>
        </div>`;
      }).join('') : '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No savings goals yet.</p>';
    }
  }

  async function load() {
    let summary, bills, planned, incomeRows;
    try {
      [summary, bills, planned, incomeRows] = await Promise.all([
        RP.api('/profile/summary'),
        RP.api('/bills'),
        RP.api('/planned-expenses'),
        RP.api('/income'),
      ]);
    } catch (e) { return; }
    loadBudgetsAndGoals();

    const monthSpend = summary.month_spend || 0;
    const income = (incomeRows.find(i => i.is_confirmed) || incomeRows[0] || {}).amount ?? summary.month_income ?? 0;
    const goal = Math.max(0, parseFloat($('goalInput') ? $('goalInput').value : 0) || 0);

    $('trueIncomeLabel').textContent = RP.inr(income);
    const billsTotal = bills.filter(b => b.is_confirmed !== false)
      .reduce((a, b) => a + Number(b.amount), 0);
    $('billsLabel').textContent = RP.inr(billsTotal);

    const now = new Date();
    const daysLeft = Math.max(1, new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate() - now.getDate());
    const plannedTotal = planned.reduce((a, p) => a + Number(p.amount), 0);
    const remaining = Math.max(0, income - monthSpend - billsTotal - plannedTotal - goal);
    $('projectedSavedLabel').textContent = RP.inr(remaining);
    $('dailySafeLabel').textContent = RP.inr(Math.round(remaining / daysLeft)) + '/day';

    // upcoming payments = confirmed bills due soon + planned expenses, soonest first
    const up = $('upcomingList');
    if (up) {
      const nowD = new Date(); nowD.setHours(0, 0, 0, 0);
      const dueLabel = (d) => {
        const days = Math.round((new Date(d).setHours(0,0,0,0) - nowD.getTime()) / 86400000);
        if (days < 0) return { txt: Math.abs(days) + 'd overdue', cls: 'text-jungle-error' };
        if (days === 0) return { txt: 'due today', cls: 'text-jungle-error' };
        if (days === 1) return { txt: 'due tomorrow', cls: 'text-jungle-secondary' };
        return { txt: 'in ' + days + 'd', cls: 'text-jungle-on-surface-variant' };
      };
      // estimate a due date for bills/subscriptions that have no next_due set
      const estimateDue = (freq) => {
        const d = new Date(nowD);
        if (freq === 'weekly') d.setDate(d.getDate() + 7);
        else if (freq === 'yearly') d.setDate(d.getDate() + 365);
        else d.setMonth(d.getMonth() + 1, 0); // monthly → end of this month
        return d;
      };
      const items = [
        // ALL confirmed bills & subscriptions, soonest first
        ...bills.filter(b => b.is_confirmed !== false)
          .map(b => {
            const d = b.next_due ? new Date(b.next_due) : estimateDue(b.frequency);
            return { date: d, title: b.merchant, sub: `${b.frequency} · ${b.category}`,
                     amount: b.amount, due: dueLabel(d) };
          }),
        ...planned.map(p => ({ date: new Date(p.planned_date), title: p.name, sub: `${p.frequency} · ${p.category}`,
                              amount: p.amount, due: dueLabel(p.planned_date) })),
      ].sort((a, b) => a.date - b.date);
      up.innerHTML = items.length ? items.map(t => `
        <div class="flex items-center justify-between p-3.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div>
            <p class="text-sm font-medium text-jungle-on-surface">${RP.fmtDate(t.date)} · ${esc(t.title)}
              <span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-surface-high ${t.due.cls} align-middle">${t.due.txt}</span></p>
            <p class="text-xs text-jungle-on-surface-variant">${esc(t.sub)}</p>
          </div>
          <span class="font-mono text-sm text-jungle-error tabular-nums">-${RP.inr(t.amount)}</span>
        </div>`).join('')
        : '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">No upcoming payments — add bills on the Profile page or planned expenses below.</p>';
    }

    // planned expenses list with delete
    const pl = $('plannedList');
    if (pl) {
      pl.innerHTML = planned.length ? planned.map(p => `
        <div class="flex items-center justify-between p-2.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div>
            <p class="text-sm text-jungle-on-surface">${esc(p.name)}</p>
            <p class="text-xs text-jungle-on-surface-variant">${RP.fmtDate(p.planned_date)} · ${p.frequency} · ${esc(p.category)}</p>
          </div>
          <div class="flex items-center gap-2">
            <span class="font-mono text-sm text-jungle-on-surface tabular-nums">${RP.inr(p.amount)}</span>
            <button type="button" data-del-planned="${p.id}" class="text-xs text-jungle-error hover:underline">✕</button>
          </div>
        </div>`).join('')
        : '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No planned expenses.</p>';
    }

    // category schedule bars
    const cs = $('catScheduleList');
    if (cs) {
      const cats = Object.entries(summary.categories || {}).sort((a, b) => b[1] - a[1]).slice(0, 6);
      cs.innerHTML = cats.length ? cats.map(([name, amt]) => `
        <div class="p-3.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div class="flex justify-between text-sm mb-1.5">
            <span class="font-medium text-jungle-on-surface">${esc(name)}</span>
            <span class="font-mono text-jungle-primary tabular-nums">${RP.inr(amt)}</span>
          </div>
          <div class="w-full h-2 rounded-full bg-jungle-surface-high overflow-hidden">
            <div class="h-full bg-jungle-secondary" style="width:${Math.min(100, Math.round(amt / (monthSpend || 1) * 100))}%"></div>
          </div>
        </div>`).join('')
        : '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">Category schedule appears after transactions are discovered.</p>';
    }
  }

  // planning card tabs
  document.querySelectorAll('.ptab').forEach(btn => {
    btn.addEventListener('click', () => {
      const tab = btn.dataset.ptab;
      const active = 'bg-jungle-primary text-jungle-on-primary border-transparent';
      const idle = 'bg-jungle-surface-high border-jungle-outline-variant text-jungle-on-surface';
      document.querySelectorAll('.ptab').forEach(b => {
        const on = b === btn;
        b.classList.toggle('bg-jungle-primary', on);
        b.classList.toggle('text-jungle-on-primary', on);
        b.classList.toggle('font-semibold', on);
        b.classList.toggle('bg-jungle-surface-high', !on);
        b.classList.toggle('text-jungle-on-surface', !on);
        b.classList.toggle('font-medium', !on);
        b.classList.toggle('border', true);
        b.classList.toggle('border-transparent', on);
        b.classList.toggle('border-jungle-outline-variant', !on);
      });
      document.querySelectorAll('[data-ppanel]').forEach(p => {
        const show = p.dataset.ppanel === tab;
        p.classList.toggle('hidden', !show);
        p.classList.toggle('flex', show);
      });
    });
  });

  document.addEventListener('click', async (e) => {
    const del = e.target.closest('[data-del-planned]');
    if (del) {
      await RP.api('/planned-expenses/' + del.dataset.delPlanned, { method: 'DELETE' });
      load();
      return;
    }
    const delGoal = e.target.closest('[data-del-goal]');
    if (delGoal) {
      await RP.api('/goals/' + delGoal.dataset.delGoal, { method: 'DELETE' });
      loadBudgetsAndGoals();
    }
  });

  const budgetBtn = $('addBudgetBtn');
  if (budgetBtn) budgetBtn.addEventListener('click', async () => {
    const category = $('budgetCatInput')?.value;
    const amount = parseFloat($('budgetAmtInput')?.value);
    if (!category || amount == null || amount < 0) { alert('Pick a category and enter a budget amount'); return; }
    try {
      await RP.api('/budgets', { method: 'POST', body: JSON.stringify({ category, amount }) });
      $('budgetAmtInput').value = '';
      loadBudgetsAndGoals();
    } catch (e) { alert('Save failed: ' + e.message); }
  });

  const goalBtn = $('addGoalBtn');
  if (goalBtn) goalBtn.addEventListener('click', async () => {
    const name = $('goalNameInput')?.value.trim();
    const target = parseFloat($('goalTargetInput')?.value);
    const monthly = parseFloat($('goalMonthlyInput')?.value);
    if (!name || !target || target <= 0) { alert('Enter a goal name and target amount'); return; }
    try {
      await RP.api('/goals', { method: 'POST', body: JSON.stringify({
        name, target_amount: target,
        monthly_contribution: isNaN(monthly) ? null : monthly,
      }) });
      $('goalNameInput').value = ''; $('goalTargetInput').value = ''; $('goalMonthlyInput').value = '';
      loadBudgetsAndGoals();
    } catch (e) { alert('Save failed: ' + e.message); }
  });

  const addBtn = $('addPlannedBtn');
  if (addBtn) addBtn.addEventListener('click', async () => {
    const name = $('plannedNameInput')?.value.trim();
    const amount = parseFloat($('plannedAmtInput')?.value);
    const date = $('plannedDateInput')?.value;
    if (!name || !amount || !date) { alert('Enter name, amount and date'); return; }
    try {
      await RP.api('/planned-expenses', { method: 'POST', body: JSON.stringify({
        name, amount, planned_date: new Date(date).toISOString(), category: 'Other',
      }) });
      $('plannedNameInput').value = ''; $('plannedAmtInput').value = ''; $('plannedDateInput').value = '';
      load();
    } catch (e) { alert('Add failed: ' + e.message); }
  });

  // goal buttons update labels live
  document.querySelectorAll('.schedule-goal-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.schedule-goal-btn').forEach(b => {
        b.className = 'schedule-goal-btn px-3 py-1.5 rounded-sm border border-jungle-outline-variant bg-jungle-surface-lowest font-mono text-xs text-jungle-on-surface hover:border-jungle-primary';
      });
      btn.className = 'schedule-goal-btn px-3 py-1.5 rounded-sm border border-jungle-primary bg-jungle-primary text-jungle-on-primary font-mono text-xs font-semibold';
      if ($('goalInput')) $('goalInput').value = btn.dataset.goal;
      load();
    });
  });
  const gi = $('goalInput');
  if (gi) gi.addEventListener('change', load);

  load();
})();

