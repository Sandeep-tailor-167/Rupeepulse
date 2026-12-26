/* RupeePulse Advisory Chatbot — slide-over panel opened from the sidebar
   "Advisory Chatbot" link (a[data-chat]). No floating button. */
(function () {
  if (!RP || !RP.token || !RP.token()) return;

  const style = document.createElement('style');
  style.textContent = `
    #rpChatOverlay{position:fixed;inset:0;z-index:70;display:none}
    #rpChatOverlay.open{display:block}
    #rpChatBackdrop{position:absolute;inset:0;background:rgba(20,8,5,.45)}
    #rpChatPanel{position:absolute;top:0;right:0;bottom:0;width:380px;max-width:92vw;
      background:#FAF9F7;border-left:1px solid #C9C0B5;display:flex;flex-direction:column;
      box-shadow:-8px 0 30px rgba(43,20,14,.3);font-family:'DM Sans',sans-serif}
    #rpChatHead{background:#2B140E;color:#FAF9F7;padding:12px 16px;display:flex;
      justify-content:space-between;align-items:center}
    #rpChatHead .t{font-family:'Playfair Display',serif;font-size:16px;display:flex;align-items:center;gap:8px}
    #rpChatHead .t .material-symbols-outlined{color:#C88A4B;font-size:20px}
    #rpChatHead button{background:none;border:none;color:#C9C0B5;cursor:pointer;font-size:18px}
    #rpChatMsgs{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:8px;font-size:13px}
    .rp-msg{max-width:88%;padding:9px 12px;border-radius:12px;line-height:1.5;white-space:pre-wrap;word-wrap:break-word}
    .rp-msg.user{align-self:flex-end;background:#4A2218;color:#FAF9F7;border-bottom-right-radius:4px}
    .rp-msg.bot{align-self:flex-start;background:#E7E1D8;color:#2B140E;border-bottom-left-radius:4px}
    .rp-msg.sys{align-self:center;background:transparent;color:#4A2218;font-size:11px;text-align:center}
    #rpChatForm{display:flex;border-top:1px solid #C9C0B5;align-items:center}
    #rpChatInput{flex:1;border:none;padding:11px 12px;font-size:13px;background:#F4F1EB;color:#2B140E;outline:none}
    #rpChatAttach{border:none;background:none;color:#8F5720;cursor:pointer;padding:0 6px;font-size:18px;line-height:1}
    #rpChatAttach:hover{color:#AD1457}
    #rpChatSend{border:none;background:#AD1457;color:#fff;padding:11px 16px;cursor:pointer;font-size:13px;font-weight:600}
    #rpChatSend:disabled{opacity:.5;cursor:default}
    .rp-file{font-size:12px;color:#4A2218;background:#fff;border:1px solid #C9C0B5;border-radius:8px;padding:8px 10px;margin-top:6px}
    .rp-file .row{display:flex;justify-content:space-between;gap:8px;padding:3px 0}
    .rp-file .dup{opacity:.55;text-decoration:line-through}
    .rp-file button{margin-top:6px;background:#2B140E;color:#FAF9F7;border:none;border-radius:6px;padding:5px 12px;font-size:12px;cursor:pointer}
    .rp-file button:disabled{opacity:.5}
  `;
  document.head.appendChild(style);

  const overlay = document.createElement('div');
  overlay.id = 'rpChatOverlay';
  overlay.innerHTML = `
    <div id="rpChatBackdrop"></div>
    <div id="rpChatPanel">
      <div id="rpChatHead">
        <span class="t"><span class="material-symbols-outlined">smart_toy</span>Advisory Chatbot</span>
        <button id="rpChatClose" title="Close">✕</button>
      </div>
      <div id="rpChatMsgs"></div>
      <form id="rpChatForm"><input id="rpChatInput" placeholder="e.g. Where did my money go this month?" autocomplete="off" maxlength="2000"><button id="rpChatAttach" type="button" title="Import receipt (image/PDF/DOCX)">📎</button><button id="rpChatSend" type="submit">Send</button><input id="rpChatFile" type="file" accept=".png,.jpg,.jpeg,.webp,.pdf,.docx" hidden></form>
    </div>`;
  document.body.appendChild(overlay);

  const msgs = overlay.querySelector('#rpChatMsgs');
  const input = overlay.querySelector('#rpChatInput');
  const send = overlay.querySelector('#rpChatSend');

  function open() {
    overlay.classList.add('open');
    if (!msgs.children.length) {
      const d = document.createElement('div');
      d.className = 'rp-msg sys';
      d.textContent = 'Hi! Ask me anything about your spending, budgets, bills or savings goals.';
      msgs.appendChild(d);
    }
    input.focus();
  }
  function close() { overlay.classList.remove('open'); }

  overlay.querySelector('#rpChatClose').addEventListener('click', close);
  overlay.querySelector('#rpChatBackdrop').addEventListener('click', close);
  document.addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('a[data-chat]');
    if (a) { e.preventDefault(); open(); }
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });

  function addMsg(text, cls) {
    const d = document.createElement('div');
    d.className = 'rp-msg ' + cls;
    d.textContent = text;
    msgs.appendChild(d);
    msgs.scrollTop = msgs.scrollHeight;
    return d;
  }

  overlay.querySelector('#rpChatForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || send.disabled) return;
    input.value = '';
    addMsg(text, 'user');
    const typing = addMsg('Thinking… (local model can take ~1 min)', 'bot');
    send.disabled = true;
    const slowTimer = setTimeout(() => { typing.textContent = 'Still thinking…'; }, 60000);
    try {
      const res = await RP.api('/chat', { method: 'POST', body: JSON.stringify({ message: text }) });
      typing.textContent = res.reply;
      if (res.offline) typing.classList.add('sys');
    } catch (err) {
      typing.textContent = 'Sorry, something went wrong. Please try again.';
    } finally {
      clearTimeout(slowTimer);
      send.disabled = false;
      input.focus();
    }
  });

  // ---- receipt import: extract via local Ollama VL model, then add payments ----
  const attachBtn = overlay.querySelector('#rpChatAttach');
  const fileInput = overlay.querySelector('#rpChatFile');
  attachBtn.addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', async () => {
    const f = fileInput.files && fileInput.files[0];
    fileInput.value = '';
    if (!f) return;
    const status = addMsg(`Reading ${f.name}… (local model can take a while)`, 'bot');
    try {
      const fd = new FormData();
      fd.append('file', f);
      const res = await fetch('/api/transactions/extract', {
        method: 'POST',
        headers: { 'Authorization': 'Bearer ' + RP.token() },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || res.statusText);
      const txns = data.transactions || [];
      if (!txns.length) {
        status.textContent = 'No payments found in that file.';
        return;
      }
      status.remove();
      renderImportCard(txns);
    } catch (err) {
      status.textContent = 'Import failed: ' + err.message;
    }
  });

  function renderImportCard(txns) {
    const card = document.createElement('div');
    card.className = 'rp-msg bot rp-file';
    const fresh = txns.filter(t => !t.duplicate);
    card.innerHTML = txns.map(t => {
      const amt = t.amount != null ? '₹' + Number(t.amount).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—';
      const label = [t.merchant, t.date, t.direction, t.category].filter(Boolean).join(' · ');
      return `<div class="row ${t.duplicate ? 'dup' : ''}"><span>${esc(label)} ${t.utr ? '· UTR ' + esc(t.utr) : ''}</span><b>${amt}</b></div>`;
    }).join('') +
      `<div style="font-size:11px;color:#8F5720">${fresh.length} new · ${txns.length - fresh.length} already exist</div>` +
      (fresh.length ? '<button type="button">Add ' + fresh.length + ' payment' + (fresh.length > 1 ? 's' : '') + '</button>' : '');
    msgs.appendChild(card);
    msgs.scrollTop = msgs.scrollHeight;
    const btn = card.querySelector('button');
    if (btn) {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        btn.textContent = 'Adding…';
        let ok = 0, fail = 0;
        for (const t of fresh) {
          try {
            await RP.api('/transactions', {
              method: 'POST',
              body: JSON.stringify({
                direction: t.direction || 'debit',
                amount: t.amount,
                merchant: t.merchant || null,
                category: t.category || null,
                tx_ref: t.utr || null,
                txn_at: t.txn_at || new Date().toISOString(),
              }),
            });
            ok++;
          } catch (e) { fail++; }
        }
        card.querySelector('.row') && (btn.textContent = `Added ${ok}` + (fail ? `, ${fail} failed` : ''));
        window.dispatchEvent(new CustomEvent('rp:tx-changed'));
      });
    }
  }

  function esc(s) { const d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; }
})();
