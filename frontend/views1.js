/* Views: dashboard, search + alternatives, billing (POS), medicines, inventory */
const batchLabel = b => `${esc(b.batch_no)} · exp ${esc(b.expiry)} · ${b.qty} left · MRP ${money(b.mrp)}`;
const goodBatches = bs => (bs || []).filter(b => !b.expired && b.qty > 0).sort((a, b) => a.expiry < b.expiry ? -1 : 1);

/* ---------- dashboard ---------- */
VIEWS.dashboard = async () => {
  const d = await api('/dashboard?' + q({ branch_id: S.branch }));
  const list = (a, f, none) => a.length ? `<table class="dt">${a.map(f).join('')}</table>` : `<p class="muted" style="margin:8px 4px">${none}</p>`;
  const coll = Object.entries(d.collection_today || {}).map(([k, v]) => `${esc(k)} ${money(v)}`).join(' · ') || 'No collections yet';
  return `<section class="hero" aria-label="Welcome"><div class="bg">${shelf(1400, 300, 11)}</div><div class="txt"><h1>Welcome back${S.me.name ? ', ' + esc(S.me.name.split(' ')[0]) : ''}!</h1><p>Healthy Choices. Better Tomorrow.</p><div class="swoosh">${swoosh(250)}</div><span class="badge">${ic('shield')}Your patients' health is our priority ${ic('heart')}</span></div><div class="doc">${pharmacist()}</div></section>
  <section class="kcards">${kc('Sales today', money(d.sales_today), d.invoices_today + ' bills')}${kc('Gross profit today', money(d.gross_profit_today))}${kc('Purchases today', money(d.purchases_today))}${kc('Customer receivable', money(d.customer_receivable))}${kc('Supplier payable', money(d.supplier_payable))}</section>
  <section class="grid3b" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
   ${panel('Insights', 'spark', (d.insights.length ? d.insights.map(i => `<p style="margin:6px 4px">• ${esc(i)}</p>`).join('') : '<p class="muted">Nothing to flag today.</p>') + `<p class="demo"><b>RULES</b>${esc(d.insights_note)}</p>`)}
   ${panel('Collections today', 'cash', `<p style="margin:8px 4px">${coll}</p>`, `<button class="lnk" data-act="nav" data-v="accounting">Accounting ${ic('arrow')}</button>`)}
   ${panel('Quick actions', 'bolt', `<div class="qa"><button data-act="nav" data-v="billing"><span class="c" style="background:#E3EFFF;color:#2F7FD1">${ic('doc')}</span>New Bill</button><button data-act="addmed"><span class="c" style="background:#DDF3EC;color:#1B8A62">${ic('plus')}</span>Add Medicine</button><button data-act="nav" data-v="assistant"><span class="c" style="background:#F1E8FF;color:#6b3fb5">${ic('spark')}</span>Ask Assistant</button></div>`)}
  </section>
  <section class="grid3b" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
   ${panel('Low stock', 'boxes', list(d.low_stock, x => `<tr><td>${esc(x.medicine)}</td><td class="r tnum">${x.available} / ${x.reorder_level}</td></tr>`, 'Nothing is below its reorder level.'), `<button class="lnk" data-act="nav" data-v="purchase">Reorder ${ic('arrow')}</button>`)}
   ${panel('Near expiry (90 days)', 'clock', list(d.near_expiry, x => `<tr><td>${esc(x.medicine)}<br><small class="muted">${esc(x.batch_no)}</small></td><td class="r tnum">${x.qty} · ${esc(x.expiry)}</td></tr>`, 'No batch expires within 90 days.'))}
   ${panel('Expired stock', 'warn', list(d.expired_stock, x => `<tr><td>${esc(x.medicine)}<br><small class="muted">${esc(x.batch_no)}</small></td><td class="r tnum">${x.qty}</td></tr>`, 'No expired stock on hand.'))}
  </section>`;
};
ACTS.addmed = () => medicineForm();

/* ---------- global unified search ---------- */
let sTimer = 0, SR = { internal: [], external: [] };
function bindSearch() {
  const inp = $('#q'), box = $('#sres');
  inp.addEventListener('input', () => {
    clearTimeout(sTimer); const v = inp.value.trim();
    if (v.length < 2) { box.hidden = true; return; }
    sTimer = setTimeout(async () => {
      box.hidden = false; box.innerHTML = `<h6>Searching…</h6>`;
      try {
        SR = await api('/search/medicines?' + q({ q: v, include_external: true }) + bq());
        const ext = SR.external || [];
        box.innerHTML = `<h6>In your catalogue</h6>` + (SR.internal.length ? SR.internal.map((m, i) => `<button class="sr-row ${m.available ? '' : 'off'}" data-act="srint" data-i="${i}"><span>${thumb(catOf(m), 26)}</span><span><b>${esc(m.name)}</b><small class="muted">${esc(m.composition)} · ${esc(m.manufacturer)}</small></span><span class="r">${m.available ? m.available + ' in stock' : 'Out of stock'}<br><small>${money(m.selling_price)}</small></span></button>`).join('') : `<p class="muted" style="margin:8px 12px">No match in your catalogue.</p>`)
          + (ext.length || (SR.providers || []).length ? `<h6>External databases (unverified)</h6>` : '') + (SR.providers || []).filter(p => !p.ok).map(p => `<p class="gate" style="margin:4px 8px">${esc(p.provider)}: ${esc(p.warning)}</p>`).join('') + (SR.providers || []).filter(p => p.stale).map(p => `<p class="gate" style="margin:4px 8px">${esc(p.provider)}: showing saved results (provider unavailable).</p>`).join('')
          + ext.map((m, i) => `<button class="sr-row" data-act="srext" data-i="${i}"><span>${ic('flask')}</span><span><b>${esc(m.name)}</b><small class="muted">${esc(m.composition || '')} · ${esc(m.manufacturer || '')} · ${esc(m.provider)}</small></span><span class="r">${m.match ? pill(m.match.status.replace('_', ' '), m.match.status === 'new' ? 'p-info' : 'p-pend') : ''}</span></button>`).join('')
          + (SR.notice ? `<p class="demo" style="margin:6px 10px">${esc(SR.notice)}</p>` : '');
      } catch (e) { box.innerHTML = `<p class="gate" style="margin:8px">${esc(e.message)}</p>`; }
    }, 300);
  });
  document.addEventListener('click', e => { if (!e.target.closest('#searchWrap')) box.hidden = true; });
  document.addEventListener('keydown', e => { if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); inp.focus(); } });
}
const catOf = m => ({ tablet: 'tablets', capsule: 'capsules', syrup: 'syrups', injection: 'injections' }[m.dosage_form] || 'tablets');
ACTS.srint = b => { $('#sres').hidden = true; medDetail(SR.internal[+b.dataset.i].id); };
ACTS.srext = b => { $('#sres').hidden = true; extDetail(SR.external[+b.dataset.i]); };

async function medDetail(id) {
  try {
    const ms = await api('/medicines?q=&' + q({ branch_id: S.branch })); const m = ms.find(x => x.id === id); if (!m) return toast('Medicine not found', true);
    const inv = (await api('/inventory?' + q({ branch_id: S.branch }))).batches.filter(b => b.medicine_id === id && b.qty > 0);
    const canSell = ['owner', 'branch_manager', 'pharmacist', 'billing'].includes(S.me.role);
    modal(m.name, `<div style="display:flex;gap:14px;align-items:center"><div style="width:120px;flex:none">${packArt({ cat: catOf(m), short: m.brand || m.name })}</div><div>${srcPill(m)} ${m.rx_class !== 'OTC' ? pill('Schedule ' + m.rx_class, 'p-moderate') : ''}<p style="margin:8px 0 2px"><b>${esc(m.composition_text)}</b></p><p class="muted" style="margin:0">${esc(m.dosage_form)} · ${esc(m.route)} · ${esc(m.manufacturer || 'manufacturer not recorded')} · ${esc(m.pack_size)}</p><p style="margin:6px 0 0">MRP <b>${money(m.mrp)}</b> · Selling <b>${money(m.selling_price)}</b> · GST ${esc(m.gst_pct)}% · HSN ${esc(m.hsn)}</p></div></div>
    <h4 style="margin:6px 0 0">Batches in this store</h4>${table([{ h: 'Batch' }, { h: 'Expiry' }, { h: 'Qty', r: 1 }, { h: 'MRP', r: 1 }], inv.map(b => `<tr><td>${esc(b.batch_no)}</td><td><span class="exp ${b.status === 'expired' ? 'bad' : b.status === 'near_expiry' ? 'near' : 'ok'}">${esc(b.expiry)}${b.status === 'expired' ? ' · expired' : ''}</span></td>${td(b.qty, 1)}${td(money(b.mrp), 1)}</tr>`), 'No stock of this medicine in this store.')}
    ${m.source === 'demo' ? demoNote('Synthetic demo medicine. Not real product information.') : ''}`,
      `<button class="btn" data-act="alts" data-id="${m.id}">${ic('tag')}Exact alternatives</button>${canSell ? `<button class="btn pri" data-act="addcart" data-id="${m.id}" ${inv.some(b => b.status !== 'expired') ? '' : 'disabled'}>${ic('cart')}Add to bill</button>` : ''}`, true);
  } catch (e) { fail(e); }
}
ACTS.alts = b => showAlternatives({ medicine_id: b.dataset.id });
ACTS.addcart = async b => { await addToCart(+b.dataset.id); closeModal(); nav('billing'); };

const altRow = (x, base) => `<tr><td><b>${esc(x.name)}</b><br><small class="muted">${esc(x.manufacturer || '')} · ${esc(x.composition)} · ${esc(x.strength)} ${esc(x.dosage_form)}</small><br>${srcPill(x)}</td>
  ${td(x.available > 0 ? x.available : '<span style="color:var(--red)">Out</span>', 1)}<td>${goodBatches(x.batches).slice(0, 2).map(b => `<small>${esc(b.batch_no)} · exp ${esc(b.expiry)} · ${b.qty}</small>`).join('<br>') || '<small class="muted">no batch</small>'}</td>${td(money(x.mrp), 1)}${td('<b>' + money(x.selling_price) + '</b>', 1)}
  ${td(x.saving_per_unit && +x.saving_per_unit > 0 ? `<span style="color:var(--green)">save ${money(x.saving_per_unit)}<br><small>${esc(x.saving_pct)}%</small></span>` : '—', 1)}<td>${x.available > 0 && ['owner', 'branch_manager', 'pharmacist', 'billing'].includes(S.me.role) ? `<button class="btn sm" data-act="addcart" data-id="${x.id}">Add</button>` : ''}</td></tr>`;
const ALTHEAD = [{ h: 'Medicine' }, { h: 'In stock', r: 1 }, { h: 'Batch / expiry' }, { h: 'MRP', r: 1 }, { h: 'Selling', r: 1 }, { h: 'Saving', r: 1 }, { h: '' }];

async function showAlternatives(params) {
  try {
    const d = await api('/alternatives?' + q(params) + bq());
    const exact = d.exact_composition.filter(x => x.id !== d.requested.id);
    modal('Smart alternatives · exact composition', `<div class="alertbox mod" style="background:#E8F6F4;border-color:#BFE3DD"><h4 style="color:var(--teal-d)">${ic('shield')}${esc(d.requested.name)}</h4><p style="margin:0">${esc(d.requested.composition)} · ${esc(d.requested.dosage_form)} · MRP ${money(d.requested.mrp)} · ${d.requested.available} in stock</p></div>
    <h4 style="margin:4px 0 0">Same ingredient, strength, form, route and release</h4>${table(ALTHEAD, exact.map(x => altRow(x)), 'No other brand with this exact composition in your catalogue.')}
    ${d.therapeutic_alternatives.length ? `<h4 style="margin:4px 0 0">Therapeutic alternatives ${pill('Pharmacist review required', 'p-moderate')}</h4>${table(ALTHEAD, d.therapeutic_alternatives.map(x => altRow(x)))}<p class="gate">Different ingredient. Not a generic equivalent: needs pharmacist review and prescription verification.</p>` : ''}
    <p class="demo"><b>RULES</b>${esc(d.notice)} Equivalence is decided only by structured composition data, never by an AI model.</p>`, `<button class="btn" data-act="close">Close</button>`, true);
  } catch (e) { fail(e); }
}

async function extDetail(c) {
  try {
    const d = await api('/alternatives/external?' + q({ branch_id: S.branch }), { method: 'POST', body: { name: c.name, composition: c.composition, strength: c.strength, dosage_form: c.dosage_form, route: c.route, release: c.release, manufacturer: c.manufacturer, mrp: c.mrp } });
    const rows = d.available_in_store || [];
    modal('External result · compare with your stock', `<div class="alertbox mod"><h4>${ic('flask')}${esc(c.name)}</h4><p style="margin:0">${esc(c.composition || '')} · ${esc(c.manufacturer || '')} · from <b>${esc(c.provider)}</b> (unverified, not in your master catalogue)</p>${c.mrp ? `<p style="margin:4px 0 0">Reference MRP in that database: ${money(c.mrp)}</p>` : ''}</div>
    <h4 style="margin:4px 0 0">Exact composition matches you stock now (cheapest first)</h4>${table(ALTHEAD, rows.map(x => altRow(x)), 'You have no in-stock medicine with exactly this composition.')}
    ${(d.in_catalogue || []).length ? `<p class="muted">In catalogue but out of stock: ${d.in_catalogue.filter(x => !x.available).map(x => esc(x.name)).join(', ') || 'none'}</p>` : ''}
    <p class="demo"><b>NOTE</b>External data stays out of your catalogue until a reviewer verifies it (Medicine Data → Verification queue).</p>`,
      `${S.me.role !== 'billing' ? `<button class="btn" data-act="stage" data-i="${SR.external.indexOf(c)}">Send to verification queue</button>` : ''}<button class="btn" data-act="close">Close</button>`, true);
  } catch (e) { fail(e); }
}
ACTS.stage = async b => {
  const c = SR.external[+b.dataset.i];
  try { await api('/providers/candidates', { method: 'POST', body: { provider: c.provider, payload: c } }); toast('Sent to the verification queue'); closeModal(); } catch (e) { fail(e); }
};

/* ---------- billing ---------- */
async function addToCart(medId) {
  const inv = (await api('/inventory?' + q({ branch_id: S.branch }))).batches.filter(b => b.medicine_id === medId && b.qty > 0 && b.status !== 'expired');
  if (!inv.length) return toast('No sellable batch in stock', true);
  const meds = await api('/medicines?q=&' + q({ branch_id: S.branch })); const m = meds.find(x => x.id === medId);
  const bs = inv.sort((a, b) => a.expiry < b.expiry ? -1 : 1).map(b => ({ batch_id: b.batch_id, batch_no: b.batch_no, qty: b.qty, expiry: b.expiry, mrp: b.mrp }));
  const ex = S.cart.find(l => l.batch_id === bs[0].batch_id);
  if (ex) ex.qty = Math.min(ex.qty + 1, bs[0].qty); else S.cart.push({ med: medId, name: m.name, rx: m.rx_class, batches: bs, batch_id: bs[0].batch_id, qty: 1, disc: 0 });
  S.alerts = null; toast(m.name + ' added');
}
const line = l => { const b = l.batches.find(x => x.batch_id == l.batch_id); return { b, amt: r2(+b.mrp * l.qty * (1 - l.disc / 100)) }; };

VIEWS.billing = async () => {
  const custs = await api('/customers');
  const recent = await api('/sales?limit=8' + bq());
  S.custs = custs;
  const est = r2(S.cart.reduce((s, l) => s + line(l).amt, 0));
  const cust = custs.find(c => c.id == S.cust);
  return `${h1('Billing (POS)', `<span class="chipsel">${ic('shield')}Safety checks run on every bill</span>`)}
  <div class="pos"><div class="col">
   ${panel('Bill items', 'cart', `<p class="muted" style="margin:0 4px 8px">Search any medicine in the top bar (press <kbd>/</kbd>). Type a brand, composition or barcode; external databases appear separately and never go on a bill.</p>` +
    (S.cart.length ? `<div class="scroll"><table class="dt"><thead><tr><th>Medicine</th><th>Batch</th><th class="r">Qty</th><th class="r">Disc %</th><th class="r">Amount</th><th></th></tr></thead><tbody>${S.cart.map((l, i) => { const { b, amt } = line(l); return `<tr><td><b>${esc(l.name)}</b>${l.rx !== 'OTC' ? `<br>${pill('Schedule ' + l.rx, 'p-moderate')}` : ''}</td><td><select data-cart="batch" data-i="${i}" aria-label="Batch">${l.batches.map(x => `<option value="${x.batch_id}" ${x.batch_id == l.batch_id ? 'selected' : ''}>${esc(x.batch_no)} · ${esc(x.expiry)} · ${x.qty}</option>`).join('')}</select></td>
     <td class="r"><input type="number" min="1" max="${b.qty}" value="${l.qty}" data-cart="qty" data-i="${i}" style="width:70px" aria-label="Quantity"></td><td class="r"><input type="number" min="0" max="100" value="${l.disc}" data-cart="disc" data-i="${i}" style="width:64px" aria-label="Discount percent"></td>${td(money(amt), 1)}<td><button class="icbtn" data-act="rmline" data-i="${i}" aria-label="Remove ${esc(l.name)}">${ic('trash')}</button> <button class="icbtn" data-act="alts" data-id="${l.med}" aria-label="Alternatives for ${esc(l.name)}">${ic('tag')}</button></td></tr>`; }).join('')}</tbody></table></div>` : `<div class="empty">${ic('cart', 'big')}<b>The bill is empty</b>Search for a medicine to begin.</div>`) + `<p class="demo"><b>NOTE</b>Server calculates GST, totals and stock checks at checkout. The amount shown is an estimate.</p>`)}
   <div id="safety">${S.alerts ? alertsHtml(S.alerts) : ''}</div>
   ${panel('Recent bills', 'list', table([{ h: 'Bill' }, { h: 'When' }, { h: 'Total', r: 1 }, { h: 'Mode' }, { h: '' }], recent.map(r => `<tr><td>${esc(r.number)}</td><td>${esc(r.created_at.slice(0, 16).replace('T', ' '))}</td>${td(money(r.total), 1)}<td>${esc(r.payment_mode)}</td><td><button class="btn sm" data-act="bill" data-id="${r.id}">View / return</button></td></tr>`), 'No bills yet.'))}
  </div>
  <div class="col">${panel('Checkout', 'cash', `<div class="fld"><label for="bc">Customer</label><select id="bc" data-cart="cust"><option value="">Walk-in customer</option>${custs.map(c => `<option value="${c.id}" ${c.id == S.cust ? 'selected' : ''}>${esc(c.name)}${c.allergies.length ? ' · allergy: ' + esc(c.allergies.join(', ')) : ''}</option>`).join('')}</select></div>
    ${cust && cust.allergies.length ? `<p class="gate">Recorded allergy: ${esc(cust.allergies.join(', '))}</p>` : ''}
    <div class="paygrid" role="group" aria-label="Payment mode">${[['cash', 'Cash', 'cash'], ['upi', 'UPI', 'qr'], ['card', 'Card', 'card'], ['wallet', 'Wallet', 'wallet'], ['credit', 'Credit', 'users']].map(([k, l, i]) => `<button data-act="paymode" data-k="${k}" aria-pressed="${(S.pay || 'cash') === k}">${ic(i)}${l}</button>`).join('')}</div>
    ${(S.pay === 'credit') ? `<div class="fld"><label for="bpaid">Paid now (₹)</label><input id="bpaid" type="number" min="0" step="0.01" value="0"></div>` : ''}
    <div class="fld"><label for="rx">Prescription ref ${S.cart.some(l => l.rx !== 'OTC') ? '(needed for scheduled medicines)' : '(optional)'}</label><input id="rx" value="${esc(S.rx || '')}" autocomplete="off"></div>
    <dl class="totals" style="margin:6px 0"><div class="pay" style="display:flex;justify-content:space-between"><span>Estimated total</span><b class="tnum">${money(est)}</b></div></dl>
    <button class="big-act pri" data-act="checkout" ${S.cart.length ? '' : 'aria-disabled="true" disabled'}>${ic('check')}Complete sale</button>
    <button class="btn" style="width:100%;margin-top:8px" data-act="clearcart" ${S.cart.length ? '' : 'disabled'}>Clear bill</button>`)}</div></div>`;
};
const alertsHtml = al => al.length ? al.map(a => `<div class="alertbox ${['High', 'Critical'].includes(a.severity) ? '' : 'mod'}"><h4>${ic('warn')}${esc(a.severity)}: ${esc(a.title)}</h4><p>${esc(a.text)}</p><p class="demo"><b>${/demo|synthetic/i.test(a.source + a.version) ? 'DEMO' : 'SOURCE'}</b>${esc(a.source)} (${esc(a.version)})</p></div>`).join('') : `<p class="demo"><b>NOTE</b>No rule in the loaded ruleset matched. This does not mean the combination is safe. The shipped ruleset is a small synthetic demo; connect a licensed clinical source before real use.</p>`;
AFTER.billing = () => { if (S.cart.length && S.alerts == null) runSafety(); };
async function runSafety() {
  try { const r = await api('/safety/check', { method: 'POST', body: { batch_ids: S.cart.map(l => +l.batch_id), customer_id: S.cust ? +S.cust : null } }); S.alerts = r.alerts; if ($('#safety')) $('#safety').innerHTML = alertsHtml(S.alerts); } catch (e) { fail(e); }
}
document.addEventListener('change', e => {
  const t = e.target; if (t.id === 'branchSel') { S.branch = +t.value; S.cart = []; S.alerts = null; return route(); }
  const k = t.dataset && t.dataset.cart; if (!k) return;
  if (k === 'cust') { S.cust = t.value; S.alerts = null; return rerender(); }
  const l = S.cart[+t.dataset.i]; if (!l) return;
  if (k === 'batch') { l.batch_id = +t.value; const b = l.batches.find(x => x.batch_id == l.batch_id); l.qty = Math.min(l.qty, b.qty); S.alerts = null; }
  if (k === 'qty') { const b = l.batches.find(x => x.batch_id == l.batch_id); l.qty = Math.max(1, Math.min(+t.value || 1, b.qty)); }
  if (k === 'disc') l.disc = Math.max(0, Math.min(+t.value || 0, 100));
  rerender();
});
ACTS.rmline = b => { S.cart.splice(+b.dataset.i, 1); S.alerts = null; rerender(); };
ACTS.clearcart = () => { S.cart = []; S.alerts = null; S.rx = ''; rerender(); };
ACTS.paymode = b => { S.rx = ($('#rx') || {}).value || ''; S.pay = b.dataset.k; rerender(); };
ACTS.checkout = () => sale([]);
async function sale(acks) {
  const paid = $('#bpaid') ? $('#bpaid').value : null;
  const body = { payment_mode: S.pay || 'cash', rx_ref: $('#rx') ? $('#rx').value : '', client_ref: S.ref || (S.ref = 'web-' + nowTs()), safety_acks: acks, customer_id: S.cust ? +S.cust : null, lines: S.cart.map(l => ({ batch_id: +l.batch_id, qty: l.qty, discount_pct: l.disc })) };
  if (paid !== null && paid !== '') body.paid = paid;
  try {
    const r = await api('/sales', { method: 'POST', body: { ...body, branch_id: S.branch } });
    S.cart = []; S.alerts = null; S.ref = null; S.rx = ''; closeModal(); showInvoice(r, true); rerender();
  } catch (e) {
    const b = e.body;
    if (e.status === 409 && b && b.alerts) {
      S.alerts = b.alerts; const need = b.alerts.filter(a => ['High', 'Critical'].includes(a.severity));
      if (isRole('owner', 'pharmacist', 'branch_manager')) {
        formModal('Pharmacist review required', [{ k: 'why', label: 'Review outcome (recorded in the audit trail)', type: 'textarea', req: true, ph: 'e.g. Patient counselled; prescriber confirmed' }],
          async v => { if (v.why.trim().length < 3) throw new Error('Describe the review'); await sale(need.map(a => ({ key: a.key, reason: v.why.trim() }))); }, 'Record review and complete');
        $('#modal .dlg-b').insertAdjacentHTML('afterbegin', alertsHtml(need));
      } else { rerender(); toast('A pharmacist must review ' + need.length + ' alert(s) before this bill can be completed.', true); }
    } else fail(e);
  }
}
function invoiceSheet(r) {
  return `<div class="sheet"><div class="hd"><div><b style="font-size:18px">Pharmetix · ${esc((S.branches.find(b => b.id == r.branch_id) || {}).name || 'Store')}</b><div class="muted">Invoice generated by the system</div></div><div style="text-align:right"><b>${esc(r.number)}</b><div class="muted">${esc(r.created_at.slice(0, 16).replace('T', ' '))}</div></div></div>
  <table><thead><tr><th>Item</th><th class="r">Qty</th><th class="r">MRP</th><th class="r">Disc</th><th class="r">Amount</th></tr></thead><tbody>${r.lines.map(l => `<tr><td>${esc((S.names && S.names[l.medicine_id]) || 'Medicine #' + l.medicine_id)}${l.returned_qty ? ` <small>(returned ${l.returned_qty})</small>` : ''}</td><td class="r">${l.qty}</td><td class="r">${money(l.mrp)}</td><td class="r">${esc(l.discount_pct)}%</td><td class="r">${money(l.amount)}</td></tr>`).join('')}</tbody></table>
  <div class="tot"><div>Taxable <b>${money(r.taxable)}</b></div><div>GST <b>${money(r.gst)}</b></div><div>Total <b>${money(r.total)}</b></div><div>Paid (${esc(r.payment_mode)}) <b>${money(r.paid)}</b></div></div>
  ${r.safety && r.safety.length ? `<p class="demo"><b>SAFETY</b>${r.safety.length} alert(s) recorded on this bill.</p>` : ''}<p class="demo"><b>NOTE</b>Check tax-invoice format requirements (GSTIN, invoice series) with your CA before using this as a legal tax invoice.</p></div>`;
}
async function showInvoice(r, fresh) {
  try { const ms = await api('/medicines?q=&' + q({ branch_id: S.branch })); S.names = Object.fromEntries(ms.map(m => [m.id, m.name])); } catch (e) { /* names are cosmetic */ }
  modal((fresh ? 'Sale saved · ' : 'Invoice · ') + r.number, invoiceSheet(r), `<button class="btn" data-act="print">${ic('print')}Print</button>${!fresh ? `<button class="btn" data-act="retform" data-id="${r.id}">${ic('ret')}Return items</button>` : ''}<button class="btn pri" data-act="close">Done</button>`, true);
  S.inv = r;
}
ACTS.print = () => window.print();
ACTS.bill = async b => { try { showInvoice(await api('/sales/' + b.dataset.id), false); } catch (e) { fail(e); } };
ACTS.retform = () => {
  const r = S.inv; const open = r.lines.filter(l => l.qty - l.returned_qty > 0);
  if (!open.length) return toast('Everything on this bill is already returned', true);
  formModal('Return items · ' + r.number, [...open.map(l => ({ k: 'l' + l.id, label: `${(S.names || {})[l.medicine_id] || 'Medicine #' + l.medicine_id} (max ${l.qty - l.returned_qty})`, type: 'number', value: 0, min: 0 })), { k: 'mode', label: 'Refund mode', type: 'select', opts: ['cash', 'upi', 'card', 'credit'] }, { k: 'reason', label: 'Reason', req: true }],
    async v => { const items = open.map(l => ({ line_id: l.id, qty: +v['l' + l.id] })).filter(i => i.qty > 0); if (!items.length) throw new Error('Enter a quantity to return'); const x = await api('/sales/' + r.id + '/returns', { method: 'POST', body: { items, refund_mode: v.mode, reason: v.reason } }); closeModal(); toast('Credit note ' + x.credit_note_no + ' · refund ' + money(x.amount)); rerender(); }, 'Process return');
};

/* ---------- medicines catalogue ---------- */
VIEWS.medicines = async () => {
  const term = S.extra.mq || '';
  const ms = await api('/medicines?' + q({ q: term, archived: S.extra.arch ? 'true' : '' }) + bq());
  const canW = isRole('owner', 'branch_manager', 'inventory');
  return `${h1('Medicines', `<input id="mq" class="sel" style="min-width:220px;padding:10px 14px" placeholder="Filter by name, brand, composition" value="${esc(term)}" aria-label="Filter medicines">${canW ? `<button class="btn" data-act="importmeds">${ic('doc')}Import file</button><button class="btn" data-act="exportmeds">Export CSV</button><button class="btn pri" data-act="addmed">${ic('plus')}Add medicine</button>` : ''}`)}
  <div class="card panel">${table([{ h: 'Medicine' }, { h: 'Composition' }, { h: 'Form' }, { h: 'Source' }, { h: 'MRP', r: 1 }, { h: 'In stock', r: 1 }, { h: '' }], ms.map(m => `<tr><td><b>${esc(m.name)}</b><br><small class="muted">${esc(m.manufacturer || '—')}${m.rx_class !== 'OTC' ? ' · Schedule ' + esc(m.rx_class) : ''}</small></td><td>${esc(m.composition_text)}</td><td>${esc(m.dosage_form)}</td><td>${srcPill(m)}</td>${td(money(m.mrp), 1)}${td(m.available ?? '', 1)}<td><button class="btn sm" data-act="meddetail" data-id="${m.id}">Open</button>${canW ? ` <button class="btn sm" data-act="editmed" data-id="${m.id}">Edit</button>` : ''}</td></tr>`), 'No medicines match.')}
  ${demoNote('Medicines marked SYNTHETIC DEMO are invented for demonstration. Replace them with your real catalogue via import or verified provider data.')}</div>`;
};
AFTER.medicines = () => { const i = $('#mq'); i.oninput = () => { clearTimeout(sTimer); sTimer = setTimeout(async () => { S.extra.mq = i.value; const pos = i.selectionStart; await route(); const n = $('#mq'); n.focus(); n.setSelectionRange(pos, pos); }, 350); }; };
ACTS.meddetail = b => medDetail(+b.dataset.id);
const FORMS = ['tablet', 'capsule', 'syrup', 'injection', 'ointment', 'drops', 'inhaler', 'other'];
function medicineForm(m) {
  const e = !!m; m = m || {};
  formModal(e ? 'Edit medicine' : 'Add medicine', [
    { k: 'name', label: 'Name', value: m.name, req: !e }, { k: 'brand', label: 'Brand', value: m.brand }, { k: 'composition', label: 'Composition', value: m.composition_text, req: !e, hint: 'e.g. Paracetamol 650 mg (use "+" between ingredients). Exact alternatives are matched on this.' },
    { k: 'manufacturer', label: 'Manufacturer', value: m.manufacturer }, { k: 'dosage_form', label: 'Dosage form', type: 'select', opts: FORMS, value: m.dosage_form || 'tablet' }, { k: 'route', label: 'Route', value: m.route || 'oral' }, { k: 'release', label: 'Release', type: 'select', opts: ['immediate', 'extended', 'modified'], value: m.release || 'immediate' },
    { k: 'category', label: 'Category', type: 'select', opts: ['tablets', 'capsules', 'syrups', 'injections', 'otc'], value: m.category || 'tablets' }, { k: 'therapeutic_class', label: 'Therapeutic class', value: m.therapeutic_class },
    { k: 'mrp', label: 'MRP (₹)', type: 'number', step: '0.01', value: m.mrp, req: !e }, { k: 'selling_price', label: 'Selling price (₹)', type: 'number', step: '0.01', value: m.selling_price }, { k: 'purchase_price', label: 'Purchase price (₹)', type: 'number', step: '0.01', value: m.purchase_price },
    { k: 'gst_pct', label: 'GST %', type: 'select', opts: ['0', '5', '12', '18'], value: m.gst_pct ? String(+m.gst_pct) : '12' }, { k: 'rx_class', label: 'Schedule', type: 'select', opts: ['OTC', 'H', 'H1', 'X'], value: m.rx_class || 'OTC' }, { k: 'barcode', label: 'Barcode', value: m.barcode }, { k: 'pack_size', label: 'Pack size', value: m.pack_size }, { k: 'reorder_level', label: 'Reorder level', type: 'number', value: m.reorder_level ?? 20 }],
    async v => { const body = { ...v, reorder_level: +v.reorder_level, gst_pct: v.gst_pct }; Object.keys(body).forEach(k => { if (body[k] === '' && !['name'].includes(k)) delete body[k]; });
      if (e) await api('/medicines/' + m.id, { method: 'PATCH', body }); else await api('/medicines', { method: 'POST', body }); closeModal(); toast(e ? 'Medicine updated' : 'Medicine added'); rerender(); }, e ? 'Save changes' : 'Add medicine', true);
}
ACTS.editmed = async b => { const ms = await api('/medicines?q='); medicineForm(ms.find(x => x.id == b.dataset.id)); };
ACTS.exportmeds = async () => { try { const r = await api('/export/medicines', { raw: true }); const u = URL.createObjectURL(await r.blob()); const a = document.createElement('a'); a.href = u; a.download = 'medicines.csv'; a.click(); URL.revokeObjectURL(u); } catch (e) { fail(e); } };
function importDialog(title, path, extraFields = '', extraAppend = () => { }) {
  modal(title, `<div class="fld"><label for="ifile">File (.csv or .xlsx)</label><input id="ifile" type="file" accept=".csv,.xlsx"></div>${extraFields}<div id="irep"></div>`, `<button class="btn" data-act="close">Close</button><button class="btn" id="iprev">Preview (nothing saved)</button><button class="btn pri" id="icommit" disabled>Import</button>`, true);
  const run = async commit => {
    const f = $('#ifile').files[0]; if (!f) return toast('Choose a file first', true);
    const fd = new FormData(); fd.append('file', f); extraAppend(fd, commit);
    try { const r = await api(path + (path.includes('?') ? '&' : '?') + 'commit=' + commit, { method: 'POST', body: fd }); $('#irep').innerHTML = `<pre style="white-space:pre-wrap;background:var(--ice);padding:10px;border-radius:10px;max-height:240px;overflow:auto;font-size:12px">${esc(JSON.stringify(r, null, 2))}</pre>`; if (commit) { toast('Import complete'); rerender(); } else $('#icommit').disabled = false; } catch (e) { $('#irep').innerHTML = `<p style="color:var(--red)">${esc(e.message)}</p>`; }
  };
  $('#iprev').onclick = () => run(false); $('#icommit').onclick = () => run(true);
}
ACTS.importmeds = () => importDialog('Import medicines', '/import/medicines');

/* ---------- inventory ---------- */
VIEWS.inventory = async () => {
  const d = await api('/inventory?' + q({ branch_id: S.branch }));
  const f = S.extra.invf || 'all'; const rows = d.batches.filter(b => f === 'all' || b.status === f);
  const canW = isRole('owner', 'branch_manager', 'inventory');
  return `${h1('Inventory', `<select class="sel" id="invf" aria-label="Filter by status">${[['all', 'All batches'], ['ok', 'In date'], ['near_expiry', 'Near expiry'], ['expired', 'Expired']].map(([k, l]) => `<option value="${k}" ${f === k ? 'selected' : ''}>${l}</option>`).join('')}</select>${canW ? `<button class="btn" data-act="importstock">${ic('doc')}Import opening stock</button>` : ''}`)}
  <section class="kcards">${kc('Stock value at cost', money(d.stock_value_at_cost))}${kc('Batches with stock', d.batches.filter(b => b.qty > 0).length)}${kc('Near expiry', d.batches.filter(b => b.status === 'near_expiry' && b.qty > 0).length)}${kc('Expired', d.batches.filter(b => b.status === 'expired' && b.qty > 0).length)}</section>
  <div class="card panel">${table([{ h: 'Medicine' }, { h: 'Batch' }, { h: 'Expiry' }, { h: 'Qty', r: 1 }, { h: 'Cost', r: 1 }, { h: 'MRP', r: 1 }, { h: '' }], rows.map(b => `<tr><td>${esc(b.medicine)}</td><td>${esc(b.batch_no)}</td><td><span class="exp ${b.status === 'expired' ? 'bad' : b.status === 'near_expiry' ? 'near' : 'ok'}">${ic(b.status === 'expired' ? 'x' : b.status === 'near_expiry' ? 'clock' : 'check')}${esc(b.expiry)}</span></td>${td(b.qty, 1)}${td(money(b.purchase_rate), 1)}${td(money(b.mrp), 1)}<td style="white-space:nowrap"><button class="btn sm" data-act="ledger" data-id="${b.batch_id}">Ledger</button>${canW ? ` <button class="btn sm" data-act="adjust" data-id="${b.batch_id}" data-q="${b.qty}">Adjust</button> <button class="btn sm" data-act="count" data-id="${b.batch_id}" data-q="${b.qty}">Count</button>${S.branches.length > 1 ? ` <button class="btn sm" data-act="transfer" data-id="${b.batch_id}">Transfer</button>` : ''}` : ''}</td></tr>`), 'No batches match.')}
  ${demoNote('Quantity is always the sum of the stock ledger (every movement is recorded and cannot be edited). Adjustments and counts create new ledger entries.')}</div>`;
};
document.addEventListener('change', e => { if (e.target.id === 'invf') { S.extra.invf = e.target.value; rerender(); } });
ACTS.ledger = async b => { try { const l = await api('/inventory/ledger?' + q({ batch_id: b.dataset.id, limit: 200 }) + bq()); modal('Stock ledger', table([{ h: 'When' }, { h: 'Reason' }, { h: 'Ref' }, { h: 'Change', r: 1 }], l.map(x => `<tr><td>${esc(x.at.slice(0, 16).replace('T', ' '))}</td><td>${esc(x.reason)}${x.note ? '<br><small class="muted">' + esc(x.note) + '</small>' : ''}</td><td>${esc(x.ref)}</td>${td((x.qty_delta > 0 ? '+' : '') + x.qty_delta, 1)}</tr>`)) + `<p class="muted">Net: <b>${l.reduce((s, x) => s + x.qty_delta, 0)}</b> units</p>`, '<button class="btn" data-act="close">Close</button>', true); } catch (e) { fail(e); } };
ACTS.adjust = b => formModal('Adjust stock (current ' + b.dataset.q + ')', [{ k: 'd', label: 'Change (+ add / − remove)', type: 'number', req: true }, { k: 'why', label: 'Reason (audited)', req: true, ph: 'e.g. Damaged, breakage' }], async v => { await api('/inventory/adjust?' + q({ branch_id: S.branch }), { method: 'POST', body: { batch_id: +b.dataset.id, qty_delta: +v.d, reason: v.why } }); closeModal(); toast('Stock adjusted'); rerender(); });
ACTS.count = b => formModal('Physical count (system ' + b.dataset.q + ')', [{ k: 'c', label: 'Counted quantity', type: 'number', min: 0, req: true }], async v => { const r = await api('/inventory/count?' + q({ branch_id: S.branch }), { method: 'POST', body: { batch_id: +b.dataset.id, counted_qty: +v.c } }); closeModal(); toast('Count recorded' + (r.difference ? ' · variance ' + r.difference : '')); rerender(); });
ACTS.transfer = b => formModal('Transfer to another branch', [{ k: 'to', label: 'To branch', type: 'select', opts: S.branches.filter(x => x.id != S.branch).map(x => [x.id, x.name]) }, { k: 'n', label: 'Quantity', type: 'number', min: 1, req: true }], async v => { await api('/inventory/transfer?' + q({ branch_id: S.branch }), { method: 'POST', body: { batch_id: +b.dataset.id, to_branch_id: +v.to, qty: +v.n } }); closeModal(); toast('Transferred'); rerender(); });
ACTS.importstock = () => importDialog('Import opening stock', '/import/opening-stock?' + q({ branch_id: S.branch }));
