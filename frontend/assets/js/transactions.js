/* Transactions page: payment history, multi-sort, filters, manual add, CSV import. */
(function () {
  if (!RP.requireAuth()) return;

  const CATEGORIES = ['Food', 'Travel', 'Shopping', 'Bills', 'Subscriptions',
    'Education', 'Healthcare', 'Entertainment', 'Rent', 'Transfers', 'Income', 'Other'];
  const $ = (id) => document.getElementById(id);
  const state = { range: 'all', q: '', category: '', direction: '', source: '', sort_by: 'date', sort_dir: 'desc' };
  let lastTxns = [];
  let suggFilter = 'all';

  function esc(s) { const d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; }

  function rangeDates() {
    const now = new Date();
    const start = new Date(now);
    if (state.range === 'today') start.setHours(0, 0, 0, 0);
    else if (state.range === 'week') start.setDate(now.getDate() - 7);
    else if (state.range === 'month') start.setMonth(now.getMonth() - 1);
    else return {};
    return { date_from: start.toISOString() };
  }

  async function load() {
    const [sortBy, sortDir] = (state.sort_by + ':' + state.sort_dir).split(':');
    const params = new URLSearchParams({
      sort_by: sortBy || 'date', sort_dir: sortDir || 'desc', limit: '500',
    });
    Object.assign(params, rangeDates());
    if (state.q) params.set('q', state.q);
    if (state.category) params.set('category', state.category);
    if (state.direction) params.set('direction', state.direction);
    if (state.source) params.set('source', state.source);

    const txns = await RP.api('/transactions?' + params.toString());
    lastTxns = txns || [];
    render(txns);
    renderRollover(txns);
    renderSuggestions();
  }

  function sourceBadge(t) {
    if (t.source === 'gmail') return '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-surface-high text-jungle-primary align-middle" title="Synced from Gmail">gmail ✓</span>';
    if (t.source === 'csv') return '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-surface-high text-jungle-on-surface-variant align-middle">csv</span>';
    return '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-surface-high text-jungle-on-surface-variant align-middle">manual</span>';
  }

  function render(txns) {
    const list = $('txList');
    $('txEmpty').classList.toggle('hidden', txns.length > 0);
    if (!txns.length) { list.innerHTML = ''; return; }
    list.innerHTML = txns.map(t => {
      const meta = [t.payment_app, t.payment_method, t.source].filter(Boolean).join(' · ') || 'manual';
      const utr = t.tx_ref ? ' · UTR ' + t.tx_ref : '';
      return `
      <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 sm:gap-4 p-3.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant transition-transform duration-150 hover:-translate-y-0.5 hover:border-jungle-primary" data-id="${t.id}">
        <div class="min-w-0 flex-1">
          <p class="text-sm font-medium text-jungle-on-surface truncate">${esc(t.merchant || t.counterparty || 'Transaction')}${t.verified ? ' <span class="text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-surface-high text-jungle-primary align-middle">verified</span>' : ''}${t.is_bill ? ' <span class="text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-secondary-container text-jungle-on-secondary align-middle">bill</span>' : ''}${t.status && t.status !== 'success' ? ` <span class="text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-error-container text-jungle-error align-middle">${esc(t.status)}</span>` : ''}${sourceBadge(t)}</p>
          <p class="text-xs text-jungle-on-surface-variant truncate" title="${esc(meta + utr)}">${RP.fmtDate(t.txn_at)} · ${esc(meta)}${t.tx_ref ? ' · <span class="font-mono">UTR ' + esc(t.tx_ref) + '</span>' : ''}</p>
        </div>
        <div class="flex items-center gap-2 sm:gap-3 shrink-0">
          <select aria-label="Category for ${esc(t.merchant || 'transaction')}" data-tx="${t.id}" class="tx-select rounded-sm bg-jungle-surface-high border border-jungle-outline-variant text-xs text-jungle-on-surface py-1 pl-2 pr-6">
            ${CATEGORIES.map(c => `<option value="${c}" ${c === t.category ? 'selected' : ''}>${c}</option>`).join('')}
          </select>
          <button type="button" data-bill="${t.id}" class="text-[10px] px-1.5 py-0.5 rounded-full ${t.is_bill ? 'bg-jungle-secondary-container text-jungle-on-secondary' : 'bg-jungle-surface-high text-jungle-on-surface-variant'} hover:border-jungle-primary shrink-0" title="Toggle bill flag">${t.is_bill ? 'bill ✓' : 'mark bill'}</button>
          <span class="font-mono text-sm ${t.direction === 'debit' ? 'text-jungle-error' : 'text-jungle-primary'} tabular-nums shrink-0">${t.direction === 'debit' ? '-' : '+'}${RP.inr(t.amount)}</span>
          <button type="button" data-del="${t.id}" class="text-jungle-error hover:text-jungle-primary text-sm px-1 shrink-0" title="Delete transaction">✕</button>
        </div>
      </div>`;
    }).join('');
  }

  function renderRollover(txns) {
    const el = $('rolloverList');
    if (!el) return;
    const totals = {};
    txns.filter(t => t.direction === 'debit' && (t.status || 'success') === 'success').forEach(t => {
      totals[t.category] = (totals[t.category] || 0) + Number(t.amount);
    });
    const cats = Object.entries(totals).sort((a, b) => b[1] - a[1]).slice(0, 6);
    if (!cats.length) {
      el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">Category spend appears here.</p>';
      return;
    }
    const max = cats[0][1] || 1;
    el.innerHTML = cats.map(([name, amt]) => `
      <div class="p-3.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
        <div class="flex justify-between text-sm mb-1.5">
          <span class="font-medium text-jungle-on-surface">${esc(name)}</span>
          <span class="font-mono text-jungle-primary tabular-nums">${RP.inr(amt)}</span>
        </div>
        <div class="w-full h-2 rounded-full bg-jungle-surface-high overflow-hidden">
          <div class="h-full bg-jungle-primary" style="width:${Math.round(amt / max * 100)}%"></div>
        </div>
      </div>`).join('');
  }

  // ---- AI Spending Suggestions (deterministic, computed locally) ----
  const ESSENTIAL = new Set(['Bills', 'Rent', 'Subscriptions', 'Healthcare', 'Education']);
  const DISCRETIONARY = ['Shopping', 'Entertainment', 'Food', 'Travel', 'Other'];

  function suggItem(tier, title, detail, amount) {
    const colors = {
      safe: 'border-l-jungle-primary',
      cut: 'border-l-jungle-error',
      stop: 'border-l-jungle-error',
    };
    return `<div class="p-3 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant border-l-4 ${colors[tier]}">
      <div class="flex items-start justify-between gap-2">
        <p class="text-sm font-medium text-jungle-on-surface">${esc(title)}</p>
        ${amount != null ? `<span class="font-mono text-sm text-jungle-on-surface tabular-nums shrink-0">${RP.inr(amount)}</span>` : ''}
      </div>
      <p class="text-xs text-jungle-on-surface-variant mt-1">${esc(detail)}</p>
    </div>`;
  }

  function renderSuggestions() {
    const el = $('suggList');
    if (!el) return;
    const debits = lastTxns.filter(t => t.direction === 'debit' && (t.status || 'success') === 'success');
    const credits = lastTxns.filter(t => t.direction === 'credit');
    const income = credits.reduce((s, t) => s + Number(t.amount || 0), 0);
    const totals = {};
    const counts = {};
    debits.forEach(t => {
      totals[t.category] = (totals[t.category] || 0) + Number(t.amount || 0);
      counts[t.category] = (counts[t.category] || 0) + 1;
    });
    const totalSpend = debits.reduce((s, t) => s + Number(t.amount || 0), 0);
    if (!debits.length) {
      el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">Add transactions to get suggestions.</p>';
      return;
    }

    const groups = { safe: [], cut: [], stop: [] };

    // Safe: essential categories comfortably under ~20% of spend each
    Object.entries(totals).forEach(([cat, amt]) => {
      if (!ESSENTIAL.has(cat)) return;
      const share = totalSpend ? amt / totalSpend : 0;
      if (share <= 0.20) {
        groups.safe.push(suggItem('safe', cat + ' — on track',
          `${RP.inr(amt)} across ${counts[cat]} payment${counts[cat] === 1 ? '' : 's'} (${Math.round(share * 100)}% of spend). Fits current pace.`, amt));
      }
    });
    if (income > 0) {
      groups.safe.push(suggItem('safe', 'Income coverage',
        `Credits total ${RP.inr(income)} — spend is ${Math.round(totalSpend / income * 100)}% of recorded inflow.`, income));
    }

    // Cut back: top discretionary categories by spend
    const disc = DISCRETIONARY
      .filter(c => totals[c])
      .map(c => [c, totals[c], counts[c] || 0])
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3);
    disc.forEach(([cat, amt, n]) => {
      const share = totalSpend ? Math.round(amt / totalSpend * 100) : 0;
      const reason = cat === 'Other'
        ? 'Uncategorized spend absorbs rollover cuts — recategorize these rows for cleaner budgets.'
        : n >= 8
          ? `Frequent small debits (${n} payments) add up fast — batch or reduce frequency.`
          : `Largest discretionary bucket at ${share}% of total spend.`;
      groups.cut.push(suggItem('cut', cat + ' — cut back', reason, amt));
    });

    // Must not: Other spike, duplicates, outsized single payments, failed repeats
    if (totals['Other'] && totalSpend && totals['Other'] / totalSpend > 0.15) {
      groups.stop.push(suggItem('stop', 'Other category spike',
        `${RP.inr(totals['Other'])} uncategorized — review and assign categories before rollover logic is accurate.`, totals['Other']));
    }
    const seen = {};
    debits.forEach(t => {
      if (!t.txn_at) return;
      const day = String(t.txn_at).slice(0, 10);
      const key = `${day}|${Number(t.amount).toFixed(2)}|${(t.merchant || t.counterparty || '').toLowerCase()}`;
      seen[key] = (seen[key] || 0) + 1;
    });
    const dups = Object.values(seen).filter(n => n > 1).length;
    if (dups) {
      groups.stop.push(suggItem('stop', 'Possible duplicate payments',
        `${dups} same-day, same-amount, same-merchant groups found — verify before they double-count.`, null));
    }
    const big = debits.filter(t => totalSpend && Number(t.amount) / totalSpend > 0.10);
    if (big.length) {
      groups.stop.push(suggItem('stop', 'Outsized payments to review',
        `${big.length} debit${big.length === 1 ? '' : 's'} exceed 10% of total spend — confirm they are planned.`, null));
    }
    const failed = lastTxns.filter(t => t.status && t.status !== 'success');
    if (failed.length) {
      const fAmt = failed.reduce((s, t) => s + Number(t.amount || 0), 0);
      groups.stop.push(suggItem('stop', 'Failed/pending payments',
        `${failed.length} non-success transaction${failed.length === 1 ? '' : 's'} totalling ${RP.inr(fAmt)} — check for retries or bank reversals.`, fAmt));
    }

    const tierMeta = {
      safe: ['Safe to Spend', 'text-jungle-primary'],
      cut: ['Cut Back / Avoid', 'text-jungle-error'],
      stop: ['Must Not Spend', 'text-jungle-error'],
    };
    const order = ['safe', 'cut', 'stop'];
    const visible = order.filter(k => suggFilter === 'all' || suggFilter === k);
    el.innerHTML = visible.map(k => `
      <div>
        <p class="text-[11px] font-semibold uppercase tracking-wide ${tierMeta[k][1]} mb-1.5">${tierMeta[k][0]}</p>
        <div class="flex flex-col gap-2">${groups[k].join('') || '<p class="text-xs text-jungle-on-surface-variant py-2">Nothing flagged here.</p>'}</div>
      </div>`).join('') || '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">No suggestions for this filter.</p>';
  }

  // ---- events ----
  document.querySelectorAll('.range-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      state.range = btn.dataset.range;
      document.querySelectorAll('.range-btn').forEach(b => {
        const active = b === btn;
        b.className = 'range-btn px-3 py-1.5 rounded-full text-xs font-medium ' +
          (active ? 'bg-jungle-primary text-jungle-on-primary font-semibold'
                  : 'bg-jungle-surface-high border border-jungle-outline-variant text-jungle-on-surface hover:border-jungle-primary');
      });
      load();
    });
  });

  let deb;
  $('txSearch').addEventListener('input', (e) => {
    clearTimeout(deb);
    deb = setTimeout(() => { state.q = e.target.value.trim(); load(); }, 350);
  });
  $('txCategory').addEventListener('change', (e) => { state.category = e.target.value; load(); });
  $('txDirection').addEventListener('change', (e) => { state.direction = e.target.value; load(); });
  $('txSource')?.addEventListener('change', (e) => { state.source = e.target.value; load(); });
  $('txSort').addEventListener('change', (e) => {
    const [b, d] = e.target.value.split(':');
    state.sort_by = b; state.sort_dir = d; load();
  });

  // category edits — unlimited, any transaction
  document.addEventListener('change', async (e) => {
    const sel = e.target.closest('.tx-select');
    if (!sel) return;
    try {
      await RP.api('/transactions/' + sel.dataset.tx, { method: 'PATCH', body: JSON.stringify({ category: sel.value }) });
      load();
    } catch (err) { alert('Update failed: ' + err.message); }
  });

  document.addEventListener('click', async (e) => {
    const billBtn = e.target.closest('[data-bill]');
    if (billBtn) {
      const row = billBtn.closest('[data-id]');
      const isBill = billBtn.textContent.trim().startsWith('bill');
      try {
        await RP.api('/transactions/' + billBtn.dataset.bill, {
          method: 'PATCH', body: JSON.stringify({ is_bill: !isBill }),
        });
        load();
      } catch (err) { alert('Update failed: ' + err.message); }
      return;
    }
    const delBtn = e.target.closest('[data-del]');
    if (delBtn) {
      if (!confirm('Delete this transaction?')) return;
      try {
        await RP.api('/transactions/' + delBtn.dataset.del, { method: 'DELETE' });
        load();
      } catch (err) { alert('Delete failed: ' + err.message); }
    }
  });

  // manual add
  $('addTxBtn').addEventListener('click', () => $('addTxForm').classList.toggle('hidden'));
  $('mCancel').addEventListener('click', () => $('addTxForm').classList.add('hidden'));
  $('mSave').addEventListener('click', async () => {
    const body = {
      direction: $('mDirection').value,
      amount: parseFloat($('mAmount').value),
      merchant: $('mMerchant').value || null,
      category: $('mCategory').value || null,
      payment_app: $('mApp')?.value.trim() || null,
      txn_at: $('mDate').value ? new Date($('mDate').value).toISOString() : new Date().toISOString(),
    };
    if (!body.amount || body.amount <= 0) { alert('Enter a valid amount'); return; }
    try {
      await RP.api('/transactions', { method: 'POST', body: JSON.stringify(body) });
      $('addTxForm').classList.add('hidden');
      load();
    } catch (e) { alert('Save failed: ' + e.message); }
  });

  // suggestion filter pills + refresh
  document.querySelectorAll('.sugg-pill').forEach(btn => {
    btn.addEventListener('click', () => {
      suggFilter = btn.dataset.sf;
      document.querySelectorAll('.sugg-pill').forEach(b => {
        const active = b === btn;
        b.className = 'sugg-pill text-[11px] px-2.5 py-1 rounded-full font-medium ' +
          (active ? 'bg-jungle-primary text-jungle-on-primary'
                  : 'bg-jungle-surface-high border border-jungle-outline-variant text-jungle-on-surface hover:border-jungle-primary');
      });
      renderSuggestions();
    });
  });
  $('suggRefresh')?.addEventListener('click', renderSuggestions);

  // CSV / Excel import — always enabled
  $('importFile').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    try {
      const res = await fetch('/api/transactions/import', {
        method: 'POST',
        headers: { 'Authorization': 'Bearer ' + RP.token() },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || res.statusText);
      alert(`Imported ${data.imported} transactions (${data.skipped} skipped as duplicates/incomplete).`);
      load();
    } catch (err) { alert('Import failed: ' + err.message); }
    e.target.value = '';
  });

  // populate category selects
  function init() {
    const opts = CATEGORIES.map(c => `<option value="${c}">${c}</option>`).join('');
    $('txCategory').innerHTML = '<option value="">All categories</option>' + opts;
    $('mCategory').innerHTML = opts;
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    $('mDate').value = now.toISOString().slice(0, 16);
  }

  window.addEventListener('rp:tx-changed', load);

  init();
  load();
})();
