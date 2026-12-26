/* Profile page: Gmail accounts (beta), income, bills, planned expenses. */
(function () {
  if (!RP.requireAuth()) return;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => { const d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; };
  const CATEGORIES = ['Food', 'Travel', 'Shopping', 'Bills', 'Subscriptions', 'Education',
    'Healthcare', 'Entertainment', 'Rent', 'Transfers', 'Income', 'Other'];
  let accounts = [];

  // ---------- Gmail accounts ----------
  async function loadAccounts() {
    try { accounts = await RP.api('/gmail/accounts'); } catch (e) { accounts = []; }
    renderAccounts();
  }

  function renderAccounts() {
    const el = $('gmailAccounts');
    if (!el) return;
    if (!accounts.length) {
      el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No Gmail account connected yet.</p>';
      return;
    }
    el.innerHTML = accounts.map(a => `
      <div class="flex items-center justify-between p-3 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
        <div class="min-w-0">
          <span class="text-sm text-jungle-on-surface">${esc(a.gmail_address)}</span>
          <p class="text-xs text-jungle-on-surface-variant">
            ${a.status === 'active' ? 'Connected' : a.status}
            ${a.last_scan_at ? ' · last scan ' + RP.fmtDate(a.last_scan_at) : ' · not scanned yet'}
            ${a.sync_status === 'running' ? ' · <span class="text-jungle-secondary font-semibold">scanning…</span>' : ''}
            ${a.error ? ' · <span class="text-jungle-error">' + esc(a.error).slice(0, 80) + '</span>' : ''}
          </p>
        </div>
        <button type="button" data-disconnect="${a.id}" class="text-xs text-jungle-error hover:underline shrink-0">Disconnect</button>
      </div>`).join('');
  }

  // ---------- Income ----------
  async function loadIncome() {
    const el = $('incomeList');
    if (!el) return;
    try {
      const rows = await RP.api('/income');
      if (!rows.length) {
        el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-2">No income source set — detected credits will appear here for confirmation.</p>';
        return;
      }
      el.innerHTML = rows.map(i => `
        <div class="flex items-center justify-between p-2.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div>
            <p class="text-sm text-jungle-on-surface">${esc(i.name)}</p>
            <p class="text-xs text-jungle-on-surface-variant">${i.frequency}${i.is_confirmed ? ' · confirmed' : ' · estimated'}</p>
          </div>
          <div class="flex items-center gap-2">
            <span class="font-mono text-sm text-jungle-primary tabular-nums">${RP.inr(i.amount)}</span>
            ${!i.is_confirmed ? `<button type="button" data-confirm-income="${i.id}" class="text-xs text-jungle-primary hover:underline">Confirm</button>` : ''}
            <button type="button" data-del-income="${i.id}" class="text-xs text-jungle-error hover:underline">Remove</button>
          </div>
        </div>`).join('');
      // keep the manual input in sync with the first/primary source
      if ($('incomeInput') && rows[0]) $('incomeInput').value = rows[0].amount;
    } catch (e) {}
  }

  // ---------- Bills / subscriptions ----------
  async function loadBills() {
    const el = $('billsList');
    if (!el) return;
    try {
      const rows = await RP.api('/bills');
      if (!rows.length) {
        el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-4 text-center">No bills yet — run detection after a Gmail scan, or add one manually.</p>';
        return;
      }
      el.innerHTML = rows.map(b => `
        <div class="bill-row flex items-center justify-between p-3 rounded-sm bg-jungle-surface-lowest border ${b.candidate ? 'border-dashed border-jungle-secondary' : 'border-jungle-outline-variant'} transition-colors duration-150 hover:border-jungle-primary">
          <div>
            <p class="text-sm font-medium text-jungle-on-surface">${esc(b.merchant)}
              ${b.candidate ? '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded-full bg-jungle-secondary-container text-jungle-on-secondary align-middle">candidate</span>' : ''}
            </p>
            <p class="text-xs text-jungle-on-surface-variant">${b.frequency} · ${b.occurrences}× seen${b.next_due ? ' · next ~' + RP.fmtDate(b.next_due) : ''}</p>
          </div>
          <div class="flex items-center gap-3">
            <span class="font-mono text-sm text-jungle-on-surface tabular-nums">${RP.inr(b.amount)}</span>
            ${b.candidate ? `<button type="button" data-confirm-bill="${b.id}" class="text-xs text-jungle-primary hover:underline">Confirm</button>` : ''}
            <button type="button" data-del-bill="${b.id}" class="text-xs text-jungle-error hover:underline">Remove</button>
          </div>
        </div>`).join('');
    } catch (e) {}
  }

  // ---------- Planned expenses ----------
  async function loadPlanned() {
    const el = $('plannedList');
    if (!el) return;
    try {
      const rows = await RP.api('/planned-expenses');
      if (!rows.length) {
        el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No planned expenses.</p>';
        return;
      }
      el.innerHTML = rows.map(p => `
        <div class="flex items-center justify-between p-2.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div>
            <p class="text-sm text-jungle-on-surface">${esc(p.name)}</p>
            <p class="text-xs text-jungle-on-surface-variant">${RP.fmtDate(p.planned_date)} · ${p.frequency} · ${esc(p.category)}</p>
          </div>
          <div class="flex items-center gap-2">
            <span class="font-mono text-sm text-jungle-on-surface tabular-nums">${RP.inr(p.amount)}</span>
            <button type="button" data-del-planned="${p.id}" class="text-xs text-jungle-error hover:underline">✕</button>
          </div>
        </div>`).join('');
    } catch (e) {}
  }

  // ---------- scanned emails + stats ----------
  async function loadEmails() {
    const el = $('emailList');
    if (!el) return;
    try {
      const rows = await RP.api('/scanned-emails?limit=30');
      if (!rows.length) {
        el.innerHTML = '<p class="text-xs text-jungle-on-surface-variant py-3 text-center">No emails scanned yet — connect Gmail and run a scan.</p>';
        return;
      }
      const badge = { transaction: ['Payment found', 'text-jungle-primary'],
                      no_payment: ['No payment detected', 'text-jungle-on-surface-variant'],
                      skipped: ['Skipped', 'text-jungle-on-surface-variant'],
                      error: ['Error', 'text-jungle-error'] };
      el.innerHTML = rows.map(r => {
        const [label, cls] = badge[r.result] || badge.skipped;
        return `<div class="flex items-center justify-between gap-2 p-2.5 rounded-sm bg-jungle-surface-lowest border border-jungle-outline-variant">
          <div class="min-w-0">
            <p class="text-xs text-jungle-on-surface truncate">${esc(r.subject || '(no subject)')}</p>
            <p class="text-[10px] text-jungle-on-surface-variant truncate">${esc(r.sender || '')}</p>
          </div>
          <span class="text-[10px] px-2 py-0.5 rounded-full bg-jungle-surface-high ${cls} shrink-0">${label}</span>
        </div>`;
      }).join('');
    } catch (e) {}
  }

  async function loadStats() {
    try {
      const s = await RP.api('/profile/summary');
      const el = $('scanStats');
      if (el) el.textContent =
        `Emails examined: ${s.emails_examined} · with payment: ${s.emails_with_payment} · no payment detected: ${s.emails_no_payment}`;
    } catch (e) {}
  }

  function refresh() {
    loadAccounts(); loadIncome(); loadBills(); loadPlanned(); loadStats(); loadEmails();
  }

  // ---------- events ----------
  $('connectGmailBtn')?.addEventListener('click', async () => {
    try {
      const { auth_url } = await RP.api('/gmail/auth-url');
      window.location.href = auth_url;
    } catch (e) { alert(e.message || 'Could not start Gmail connect'); }
  });

  $('rescanBtn')?.addEventListener('click', async () => {
    if (!accounts.length) { alert('Connect a Gmail account first.'); return; }
    try {
      await RP.api('/gmail/accounts/' + accounts[0].id + '/scan?full=true', { method: 'POST' });
      RP.api('/bills/detect', { method: 'POST' }).catch(() => {});
      alert('Deep scan started — this re-checks your full mail history. Watch the progress bar on the dashboard.');
    } catch (e) { alert('Scan failed: ' + e.message); }
  });

  $('detectBillsBtn')?.addEventListener('click', async () => {
    try {
      const r = await RP.api('/bills/detect', { method: 'POST' });
      alert(r.new_candidates ? `${r.new_candidates} bill candidate(s) detected.` : 'No new recurring payments detected yet.');
      loadBills();
    } catch (e) { alert('Detection failed: ' + e.message); }
  });

  $('saveIncomeBtn')?.addEventListener('click', async () => {
    const amount = parseFloat($('incomeInput')?.value);
    if (!amount || amount <= 0) { alert('Enter a valid monthly income'); return; }
    try {
      await RP.api('/income', { method: 'POST', body: JSON.stringify({ name: 'Salary', amount, frequency: 'monthly', is_confirmed: true }) });
      loadIncome();
    } catch (e) { alert('Save failed: ' + e.message); }
  });

  $('addBillManualBtn')?.addEventListener('click', async () => {
    const merchant = $('billNameInput2')?.value.trim();
    const amount = parseFloat($('billAmtInput2')?.value);
    if (!merchant || !amount) { alert('Enter bill name and amount'); return; }
    const due = $('billDueInput2')?.value;
    try {
      await RP.api('/bills', { method: 'POST', body: JSON.stringify({
        merchant, amount,
        frequency: $('billFreqInput2')?.value || 'monthly',
        next_due: due ? new Date(due + 'T00:00:00').toISOString() : null,
        is_confirmed: true,
      }) });
      $('billNameInput2').value = ''; $('billAmtInput2').value = ''; $('billDueInput2').value = '';
      loadBills();
    } catch (e) { alert('Add failed: ' + e.message); }
  });

  $('addPlannedBtn')?.addEventListener('click', async () => {
    const name = $('plannedNameInput')?.value.trim();
    const amount = parseFloat($('plannedAmtInput')?.value);
    const date = $('plannedDateInput')?.value;
    if (!name || !amount || !date) { alert('Enter name, amount and date'); return; }
    try {
      await RP.api('/planned-expenses', { method: 'POST', body: JSON.stringify({
        name, amount, planned_date: new Date(date).toISOString(), category: $('plannedCatInput')?.value || 'Other',
      }) });
      $('plannedNameInput').value = ''; $('plannedAmtInput').value = ''; $('plannedDateInput').value = '';
      loadPlanned();
    } catch (e) { alert('Add failed: ' + e.message); }
  });

  document.addEventListener('click', async (e) => {
    const t = e.target;
    const disconnect = t.closest('[data-disconnect]');
    if (disconnect) {
      if (!confirm('Disconnect this Gmail account? Syncing stops; stored transactions are kept.')) return;
      await RP.api('/gmail/accounts/' + disconnect.dataset.disconnect, { method: 'DELETE' });
      loadAccounts(); return;
    }
    const confirmBill = t.closest('[data-confirm-bill]');
    if (confirmBill) {
      await RP.api('/bills/' + confirmBill.dataset.confirmBill, { method: 'PATCH', body: JSON.stringify({ is_confirmed: true }) });
      loadBills(); return;
    }
    const delBill = t.closest('[data-del-bill]');
    if (delBill) { await RP.api('/bills/' + delBill.dataset.delBill, { method: 'DELETE' }); loadBills(); return; }
    const confirmInc = t.closest('[data-confirm-income]');
    if (confirmInc) {
      await RP.api('/income/' + confirmInc.dataset.confirmIncome, { method: 'PATCH', body: JSON.stringify({ name: 'Salary', amount: parseFloat($('incomeInput')?.value) || 0, frequency: 'monthly', is_confirmed: true }) });
      loadIncome(); return;
    }
    const delInc = t.closest('[data-del-income]');
    if (delInc) { await RP.api('/income/' + delInc.dataset.delIncome, { method: 'DELETE' }); loadIncome(); return; }
    const delPlan = t.closest('[data-del-planned]');
    if (delPlan) { await RP.api('/planned-expenses/' + delPlan.dataset.delPlanned, { method: 'DELETE' }); loadPlanned(); return; }
  });

  // Returning from Gmail OAuth callback → auto-start first scan
  const qp = new URLSearchParams(location.search);
  if (qp.get('gmail_connected') && accounts.length) {
    RP.api('/gmail/accounts/' + accounts[0].id + '/scan', { method: 'POST' })
      .then(() => alert('Gmail connected — historical scan started. Watch the progress bar on the dashboard.'))
      .catch(() => {});
    history.replaceState({}, '', 'profile.html');
  }
  if (qp.get('gmail_error')) {
    alert('Gmail connect failed: ' + qp.get('gmail_error'));
    history.replaceState({}, '', 'profile.html');
  }

  refresh();
})();
