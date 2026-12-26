/* Dashboard: live profile summary, today's transactions, sync progress. */
(function () {
  if (!RP.requireAuth()) return;

  const CATEGORIES = ['Food', 'Travel', 'Shopping', 'Bills', 'Subscriptions',
    'Education', 'Healthcare', 'Entertainment', 'Rent', 'Transfers', 'Income', 'Other'];
  const CAT_COLORS = ['#2B140E', '#C88A4B', '#AD1457', '#6E735E', '#8F5720', '#565A48', '#0F766E', '#A16207'];
  const MAX_SLICES = 6;
  let summary = null;
  let gmailAccountId = null;
  let paceCtx = null; // {income, spend, bills, planned} for the pace card

  const $ = (id) => document.getElementById(id);

  function esc(s) { const d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; }

  // Build donut slices: top MAX_SLICES-1 categories + "Other" for the remainder
  function buildSlices(categories) {
    const cats = Object.entries(categories || {}).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
    if (!cats.length) return [];
    const total = cats.reduce((a, [, v]) => a + v, 0);
    let top = cats.slice(0, MAX_SLICES - 1);
    const rest = cats.slice(MAX_SLICES - 1).reduce((a, [, v]) => a + v, 0);
    const rows = top.map(([name, amt]) => ({ name, amount: amt }));
    if (rest > 0) {
      const existing = rows.find(r => r.name === 'Other');
      if (existing) existing.amount += rest;
      else rows.push({ name: 'Other', amount: rest });
    }
    return rows.map((r, i) => ({
      ...r, color: CAT_COLORS[i % CAT_COLORS.length],
      pct: total ? (r.amount / total) * 100 : 0,
    }));
  }

  // Annular-sector path in a 0-100 viewBox; a0/a1 in degrees, 0 = +x axis
  function arcPath(cx, cy, rOut, rIn, a0, a1) {
    const rad = (d) => (d * Math.PI) / 180;
    const large = a1 - a0 > 180 ? 1 : 0;
    const p = (r, a) => [cx + r * Math.cos(rad(a)), cy + r * Math.sin(rad(a))];
    const [x0, y0] = p(rOut, a0), [x1, y1] = p(rOut, a1);
    const [x2, y2] = p(rIn, a1), [x3, y3] = p(rIn, a0);
    const f = (n) => n.toFixed(2);
    return `M${f(x0)} ${f(y0)} A${rOut} ${rOut} 0 ${large} 1 ${f(x1)} ${f(y1)}` +
           ` L${f(x2)} ${f(y2)} A${rIn} ${rIn} 0 ${large} 0 ${f(x3)} ${f(y3)} Z`;
  }

  function drawDonut(slices) {
    const svg = $('donutChart');
    if (!svg) return;
    if (!slices.length) { svg.innerHTML = ''; return; }
    const CX = 50, CY = 50, ROUT = 47, RIN = 33; // inner ≈ 70% of outer → wide cutout
    let angle = -90;
    svg.innerHTML = slices.map(s => {
      let sweep = (s.pct / 100) * 360;
      if (sweep >= 359.99) sweep = 359.99; // avoid degenerate full-circle arc
      const a0 = angle, a1 = angle + sweep;
      angle = a1;
      const tip = `${s.name}: ${RP.inr(s.amount)} (${s.pct.toFixed(1)}%)`;
      return `<path class="slice" d="${arcPath(CX, CY, ROUT, RIN, a0, a1)}" fill="${s.color}" data-tip="${esc(tip).replace(/"/g, '&quot;')}"><title>${esc(tip)}</title></path>`;
    }).join('');

    const tip = $('donutTip');
    svg.onmousemove = (e) => {
      const p = e.target.closest && e.target.closest('.slice');
      if (!p || !tip) return;
      tip.textContent = p.dataset.tip;
      tip.classList.remove('hidden');
      const box = svg.closest('.relative').getBoundingClientRect();
      tip.style.left = Math.min(e.clientX - box.left + 12, box.width - tip.offsetWidth - 4) + 'px';
      tip.style.top = Math.max(e.clientY - box.top - 30, 4) + 'px';
    };
    svg.onmouseleave = () => tip && tip.classList.add('hidden');
  }

  function renderUser() {
    const u = RP.user();
    if (!u) return;
    const name = u.display_name || u.email || 'there';
    const first = name.split(' ')[0];
    $('userName').textContent = name;
    $('userAvatar').textContent = (u.display_name || u.email || '?').slice(0, 2).toUpperCase();
    $('greetingTitle').textContent = 'Hey ' + first + ', here’s your live cashflow.';
  }

  function renderSummary(s) {
    summary = s;
    const slices = buildSlices(s.categories);
    // totals reflect the exact slice dataset shown in the chart
    const catSum = slices.reduce((a, sl) => a + sl.amount, 0) || s.month_spend;
    RP.animateValue($('donutTotal'), catSum);
    $('catTotal').textContent = 'Total: ' + RP.inr(catSum);
    $('userIncome').textContent = RP.inr(s.month_income) + '/mo identified';
    $('todayTxBadge').textContent = s.today_transactions + ' today';
    if ($('ovSpend')) $('ovSpend').textContent = RP.inr(s.month_spend);
    if ($('ovTxns')) $('ovTxns').textContent = s.total_transactions || 0;
    if ($('ovIncome')) $('ovIncome').textContent = RP.inr(s.month_income);

    const monthName = new Date().toLocaleString('en-IN', { month: 'long' });
    if ($('breakdownTitle')) $('breakdownTitle').textContent = monthName + ' spending breakdown';
    if ($('donutLabel')) $('donutLabel').textContent = 'Spent ' + new Date().toLocaleString('en-IN', { month: 'short' });

    drawDonut(slices);

    const legend = $('catLegend');
    if (!slices.length) {
      legend.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">No spending discovered yet — connect Gmail or add transactions manually.</p>';
      return;
    }
    legend.innerHTML = slices.map(sl => `
      <div class="flex items-center justify-between text-sm">
        <span class="flex items-center gap-2 text-jungle-on-surface min-w-0">
          <span class="w-2.5 h-2.5 rounded-full shrink-0" style="background:${sl.color}"></span>
          <span class="truncate">${esc(sl.name)}</span>
          <span class="font-mono text-[10px] text-jungle-on-surface-variant tabular-nums">${sl.pct.toFixed(1)}%</span>
        </span>
        <span class="font-mono tabular-nums text-jungle-on-surface shrink-0">${RP.inr(sl.amount)}</span>
      </div>`).join('');

    // advisor headline: real data
    const head = $('advisorHeadline');
    if (head && !head.dataset.locked) {
      head.textContent = s.month_spend > 0
        ? `So far this month you’ve spent ${RP.inr(s.month_spend)} across ${s.total_transactions} transactions${s.month_income ? `, against ${RP.inr(s.month_income)} identified income` : ''}.`
        : 'No transactions discovered yet. Connect Gmail or add one manually to start building your profile.';
    }
  }

  function catOptions(selected) {
    return CATEGORIES.map(c =>
      `<option value="${c}" ${c === selected ? 'selected' : ''}>${c}</option>`).join('');
  }

  async function renderToday() {
    const list = $('todayTxList');
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const txns = await RP.api('/transactions?date_from=' + encodeURIComponent(today.toISOString()) + '&sort_by=date&sort_dir=desc&limit=50');
    if (!txns.length) {
      list.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No transactions yet today.</p>';
      return;
    }
    list.innerHTML = txns.map(t => `
      <div class="tx-row flex items-center justify-between gap-2 p-2.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant transition-colors duration-150 hover:border-jungle-primary" data-id="${t.id}">
        <div class="min-w-0">
          <p class="text-sm font-medium text-jungle-on-surface">${esc(t.merchant || t.counterparty || 'Transaction')}
            ${t.verified ? '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-surface-high text-jungle-primary align-middle">verified</span>' : ''}
            ${t.is_bill ? '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-secondary-container text-jungle-on-secondary align-middle">bill</span>' : ''}
          </p>
          <p class="text-xs text-jungle-on-surface-variant">${esc(t.payment_app || t.source)} · ${RP.fmtDate(t.txn_at)}</p>
        </div>
        <div class="flex items-center gap-2 shrink-0">
          <select aria-label="Category" data-tx="${t.id}" class="tx-select rounded-sm bg-jungle-surface-high border border-jungle-outline-variant text-xs text-jungle-on-surface py-1 pl-2 pr-6">${catOptions(t.category)}</select>
          <span class="font-mono text-sm ${t.direction === 'debit' ? 'text-jungle-error' : 'text-jungle-primary'} tabular-nums">${t.direction === 'debit' ? '-' : '+'}${RP.inr(t.amount)}</span>
        </div>
      </div>`).join('');
  }

  // Unlimited category edits — PATCH on every change
  document.addEventListener('change', async (e) => {
    const sel = e.target.closest('.tx-select');
    if (!sel) return;
    try {
      await RP.api('/transactions/' + sel.dataset.tx, {
        method: 'PATCH', body: JSON.stringify({ category: sel.value }),
      });
      refresh();
    } catch (err) { alert('Category update failed: ' + err.message); }
  });

  // Savings Schedule Pace — real projection: income − spend − bills − planned − goal
  function renderPace() {
    if (!paceCtx) return;
    const goal = window.RPGoal != null ? window.RPGoal : 6000;
    const billsTotal = (paceCtx.bills || []).filter(b => b.is_confirmed !== false)
      .reduce((a, b) => a + Number(b.amount || 0), 0);
    const plannedTotal = (paceCtx.planned || []).reduce((a, p) => a + Number(p.amount || 0), 0);
    const projected = Math.max(0, (paceCtx.income || 0) - (paceCtx.spend || 0) - billsTotal - plannedTotal - goal);
    const pct = goal > 0 ? (projected / goal) * 100 : 0;

    const arc = $('paceArc'), lbl = $('pacePct');
    if (arc) arc.style.strokeDasharray = Math.min(Math.max(pct, 0), 100) + ' 100'; // arc capped at 100%
    if (lbl) lbl.textContent = Math.round(pct) + '%';
    if ($('projectedLabel')) $('projectedLabel').textContent = RP.inr(projected);
    if ($('targetLabel')) $('targetLabel').textContent = RP.inr(goal);
    const badge = $('paceBadge');
    if (badge) {
      const diff = projected - goal;
      badge.textContent = (diff >= 0 ? '+' : '−') + RP.inr(Math.abs(diff)) + (diff >= 0 ? ' ahead' : ' behind');
    }
  }
  window.__renderPace = renderPace;

  async function refresh() {
    try {
      const [s, accts, bills, planned, incomeRows] = await Promise.all([
        RP.api('/profile/summary'), RP.api('/gmail/accounts'),
        RP.api('/bills').catch(() => []), RP.api('/planned-expenses').catch(() => []),
        RP.api('/income').catch(() => []),
      ]);
      renderSummary(s);
      renderToday();
      if (accts && accts.length) gmailAccountId = accts[0].id;
      const inc = (incomeRows || []).find(i => i.is_confirmed) || (incomeRows || [])[0];
      paceCtx = { income: inc ? Number(inc.amount) : (s.month_income || 0), spend: s.month_spend || 0, bills, planned };
      renderPace();
    } catch (e) { /* 401 already redirects */ }
  }

  function wireSync() {
    const btn = $('syncMailBtn');
    if (!btn) return;
    btn.addEventListener('click', async () => {
      if (!gmailAccountId) {
        alert('No Gmail account connected. Connect one from the Profile page.');
        return;
      }
      try {
        await RP.api('/gmail/accounts/' + gmailAccountId + '/scan', { method: 'POST' });
        showSyncBar(0, 'Scan started…');
      } catch (e) { alert('Sync failed: ' + e.message); }
    });
  }

  function showSyncBar(pct, label) {
    const bar = $('syncBar');
    if (!bar) return;
    bar.classList.remove('hidden');
    $('syncBarFill').style.width = (pct || 0) + '%';
    $('syncBarPct').textContent = (pct || 0) + '%';
    if (label) $('syncBarLabel').lastChild.textContent = ' ' + label;
  }

  function connectSSE() {
    RP.connectEvents((event, data) => {
      if (event === 'email_processed' && data.percent != null) {
        showSyncBar(data.percent, `Scanning… ${data.examined}/${data.total} mails, ${data.found} payments found`);
      } else if (event === 'transaction_discovered') {
        renderToday();
      } else if (event === 'sync_completed') {
        showSyncBar(100, `Done — ${data.found} payments from ${data.examined} mails`);
        refresh();
        setTimeout(() => $('syncBar') && $('syncBar').classList.add('hidden'), 6000);
      } else if (event === 'sync_warning') {
        showSyncBar(null, 'Warning: ' + (data.error || 'sync issue'));
      } else if (event === 'snapshot') {
        renderSummary(data);
        renderToday();
      }
    });
  }

  renderUser();
  refresh();
  wireSync();
  connectSSE();
})();

/* Goal presets + advisor chips (moved from inline script) */
(function () {
  var targetLabel = document.getElementById('targetLabel');
  document.querySelectorAll('.goal-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var target = parseInt(btn.getAttribute('data-target'), 10) || 0;
      document.querySelectorAll('.goal-btn').forEach(function (b) {
        b.classList.remove('border-jungle-primary', 'bg-jungle-primary', 'text-jungle-on-primary');
        b.classList.add('border-jungle-outline-variant', 'bg-jungle-surface-lowest', 'text-jungle-on-surface');
      });
      btn.classList.remove('border-jungle-outline-variant', 'bg-jungle-surface-lowest', 'text-jungle-on-surface');
      btn.classList.add('border-jungle-primary', 'bg-jungle-primary', 'text-jungle-on-primary');
      if (targetLabel) targetLabel.textContent = RP.inr(target);
      window.RPGoal = target;
      if (window.__renderPace) window.__renderPace();
    });
  });

  var advisorHeadline = document.getElementById('advisorHeadline');
  function answerQuery(q) {
    if (!advisorHeadline) return;
    var lower = q.toLowerCase();
    if (lower.indexOf('20%') !== -1 || lower.indexOf('food') !== -1) {
      advisorHeadline.textContent = 'What-If Result: Cutting food delivery by 20% saves ₹1,080/month, lifting your projected December savings to ₹7,530.';
    } else if (lower.indexOf('100') !== -1) {
      advisorHeadline.textContent = 'What-If Result: Saving ₹100 every day adds ₹3,000/month — raising your daily safe-to-spend buffer by ₹272.';
    } else if (lower.indexOf('5,000') !== -1 || lower.indexOf('5000') !== -1 || lower.indexOf('afford') !== -1) {
      advisorHeadline.textContent = 'What-If Result: A ₹5,000 purchase right now would reduce your ₹6,000 savings goal to ₹1,450 unless split across 2 months.';
    } else {
      advisorHeadline.textContent = 'Food delivery contributed the largest share of your ₹3,000 increase this month, led by late-night Swiggy & Zomato orders rather than recurring bills.';
    }
  }
  document.querySelectorAll('.advisor-chip').forEach(function (chip) {
    chip.addEventListener('click', function () {
      answerQuery(chip.getAttribute('data-prompt') || '');
    });
  });
})();
