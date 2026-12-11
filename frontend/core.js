/* Pharmetix app core: state, API client, shell, router, modals, form helper. Depends on art.js (icons, artwork, helpers). */
const API = '/api';
const S = { token: sessionStorage.getItem('pmx_token') || '', me: null, view: 'dashboard', branches: [], branch: null, cart: [], cust: null, extra: {} };
const nowTs = () => Date.now();
const money = n => inr(n || 0);
const isRole = (...r) => r.includes(S.me && S.me.role);
const MGR = ['owner', 'branch_manager'];

async function api(path, o = {}) {
  const h = { Authorization: 'Bearer ' + S.token };
  if (o.body && !(o.body instanceof FormData)) { h['Content-Type'] = 'application/json'; o = { ...o, body: JSON.stringify(o.body) }; }
  let r;
  try { r = await fetch(API + path, { ...o, headers: { ...h, ...(o.headers || {}) } }); }
  catch (e) { const x = new Error('Cannot reach the server. Check your connection.'); x.status = 0; throw x; }
  if (o.raw && r.ok) return r;
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = j.error ?? j.detail;
    const msg = typeof d === 'string' ? d : (d && d.message) || (Array.isArray(d) ? d.map(x => (x.loc || []).slice(1).join('.') + ': ' + x.msg).join('; ') : 'Request failed');
    const e = new Error(msg); e.status = r.status; e.body = d;
    if (r.status === 401 && S.token) { sessionStorage.removeItem('pmx_token'); S.token = ''; S.me = null; showLogin('Your session expired. Please sign in again.'); }
    throw e;
  }
  return j;
}
const q = p => Object.entries(p).filter(([, v]) => v !== '' && v != null).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&');
const bq = () => (S.branch ? '&branch_id=' + S.branch : '');

function toast(t, bad) { const e = document.createElement('div'); e.className = 'toast'; if (bad) e.style.background = '#8E1F1F'; e.textContent = t; $('#toasts').appendChild(e); setTimeout(() => e.remove(), bad ? 6000 : 3200); }
const fail = e => toast(e.message || String(e), true);

function modal(title, body, foot = '', wide = false) {
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  $('#modal').innerHTML = `<div class="scrim" data-scrim><div class="dlg ${wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><header><h3>${esc(title)}</h3><button class="x" data-act="close" aria-label="Close">${ic('x')}</button></header><div class="dlg-b">${body}</div>${foot ? `<footer>${foot}</footer>` : ''}</div></div>`;
  const f = $('#modal .dlg input,#modal .dlg select,#modal .dlg textarea'); f && f.focus();
}
const closeModal = () => { try { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); } catch (e) { /* ignore */ } $('#modal').replaceChildren(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });

/* Generic form dialog: fields [{k,label,type,opts,value,req,hint,ph}] -> submit(values) */
function formModal(title, fields, submit, label = 'Save', wide = false) {
  const inp = f => {
    const id = 'f_' + f.k, v = f.value ?? '';
    if (f.type === 'select') return `<select id="${id}">${f.opts.map(o => { const [val, txt] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(val)}" ${String(val) === String(v) ? 'selected' : ''}>${esc(txt)}</option>`; }).join('')}</select>`;
    if (f.type === 'textarea') return `<textarea id="${id}" placeholder="${esc(f.ph || '')}">${esc(v)}</textarea>`;
    return `<input id="${id}" type="${f.type || 'text'}" value="${esc(v)}" placeholder="${esc(f.ph || '')}" ${f.step ? `step="${f.step}"` : ''} ${f.min != null ? `min="${f.min}"` : ''} autocomplete="off">`;
  };
  modal(title, `<form id="mform" style="display:contents">${fields.map(f => `<div class="fld"><label for="f_${f.k}">${esc(f.label)}${f.req ? ' *' : ''}</label>${inp(f)}${f.hint ? `<small class="muted" style="font-weight:500">${esc(f.hint)}</small>` : ''}</div>`).join('')}<p class="err" id="merr" style="color:var(--red);margin:0" role="alert"></p></form>`,
    `<button class="btn" data-act="close" type="button">Cancel</button><button class="btn pri" id="msave" type="button">${esc(label)}</button>`, wide);
  const go = async () => {
    const vals = {};
    for (const f of fields) { let v = $('#f_' + f.k).value; if (f.req && !String(v).trim()) { $('#merr').textContent = f.label + ' is required'; return; } vals[f.k] = v; }
    $('#msave').disabled = true;
    try { await submit(vals); } catch (e) { $('#merr').textContent = e.message; $('#msave').disabled = false; }
  };
  $('#msave').onclick = go; $('#mform').onsubmit = e => { e.preventDefault(); go(); };
}

const pill = (t, cls = 'p-info') => `<span class="pill ${cls}">${esc(t)}</span>`;
const srcPill = m => m.data_source === 'demo' || m.source === 'demo' ? `<span class="pill" style="background:#FFF0D2;color:var(--amber-t)" title="Invented demo data, not real medicine information">SYNTHETIC DEMO</span>`
  : ((m.verified) ? pill('Verified', 'p-ok') : pill('Unverified', 'p-pend'));
const table = (cols, rows, empty = 'Nothing here yet.') => rows.length ? `<div class="scroll"><table class="dt"><thead><tr>${cols.map(c => `<th class="${c.r ? 'r' : ''}">${esc(c.h)}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>` : `<div class="empty">${ic('list', 'big')}<b>${esc(empty)}</b></div>`;
const td = (v, r) => `<td class="${r ? 'r tnum' : ''}">${v}</td>`;
const kc = (l, v, sub = '') => `<div class="card kc"><small>${esc(l)}</small><b class="tnum">${v}</b>${sub ? `<small>${sub}</small>` : ''}</div>`;
const h1 = (t, right = '') => `<div class="h1row"><h1>${esc(t)}</h1><span class="spacer"></span>${right}</div>`;
const panel = (title, icon, body, right = '') => `<div class="card panel"><div class="phead"><h2>${icon ? ic(icon) : ''}${esc(title)}</h2>${right}</div>${body}</div>`;
const tabsBar = (id, items, cur) => `<div class="tabs" role="tablist" data-tabs="${id}">${items.map(([k, l]) => `<button role="tab" data-act="tab" data-g="${id}" data-k="${k}" aria-selected="${cur === k}">${esc(l)}</button>`).join('')}</div>`;
const tab = (g, d) => S.extra['tab_' + g] || d;
const demoNote = t => `<p class="demo"><b>DEMO</b>${esc(t)}</p>`;
const errBox = e => `<div class="card panel"><div class="empty">${ic('warn', 'big')}<b>${esc(e.message)}</b>${e.status === 403 ? '<span>Your role or plan does not include this. Ask the owner, or see Settings → Subscription.</span>' : ''}</div></div>`;

/* ---------- navigation ---------- */
const NAVS = {
  owner: ['dashboard', 'billing', 'medicines', 'inventory', 'purchase', 'customers', 'accounting', 'providers', 'assistant', 'settings'],
  pharmacist: ['dashboard', 'billing', 'medicines', 'inventory', 'customers', 'assistant'],
  billing: ['billing', 'medicines', 'customers', 'assistant'],
  inventory: ['dashboard', 'medicines', 'inventory', 'purchase', 'providers'],
  accountant: ['dashboard', 'accounting', 'purchase'],
  platform_admin: ['platform'],
};
NAVS.branch_manager = NAVS.owner;
const NAVMETA = { dashboard: ['Dashboard', 'home'], billing: ['Billing (POS)', 'cart'], medicines: ['Medicines', 'pill'], inventory: ['Inventory', 'boxes'], purchase: ['Purchase', 'truck'], customers: ['Customers', 'users'], accounting: ['Accounting & GST', 'chart'], providers: ['Medicine Data', 'flask'], assistant: ['AI Assistant', 'spark'], settings: ['Settings', 'gear'], platform: ['Platform Admin', 'shield'] };

function paintChrome() {
  const items = NAVS[S.me.role] || ['dashboard'];
  $('#side').innerHTML = items.map(k => `<button class="nv" data-act="nav" data-v="${k}" ${S.view === k ? 'aria-current="page"' : ''}>${ic(NAVMETA[k][1])}<span class="lbl">${NAVMETA[k][0]}</span></button>`).join('') + `<div class="sidepromo"><p>Smart Pharmacy.<em>Healthy India.</em></p><div class="art">${blister(120)}</div></div>`;
  $('#uname').textContent = S.me.name; $('#roleLbl').textContent = S.me.role.replace('_', ' ');
  const bs = $('#branchSel');
  if (S.me.role === 'platform_admin') bs.style.display = 'none';
  else {
    bs.style.display = '';
    bs.innerHTML = S.branches.map(b => `<option value="${b.id}" ${b.id == S.branch ? 'selected' : ''}>${esc(b.name)}</option>`).join('');
    bs.disabled = !!S.me.branch_id || S.branches.length < 2;
  }
}
function nav(v) { if (location.hash !== '#' + v) location.hash = v; else route(); }
async function route() {
  if (!S.me) return;
  const allowed = NAVS[S.me.role] || ['dashboard'];
  let v = location.hash.slice(1); if (!allowed.includes(v)) v = allowed[0];
  S.view = v; paintChrome();
  if (document.activeElement && document.activeElement !== document.body && document.activeElement.blur) document.activeElement.blur();
  $('#main').replaceChildren(); $('#main').insertAdjacentHTML('afterbegin', `<div class="view"><div class="empty">${ic('clock', 'big')}<b>Loading…</b></div></div>`);
  try { const html = await VIEWS[v](); if (S.view === v) $('#main').innerHTML = `<div class="view">${html}</div>`; if (AFTER[v]) AFTER[v](); }
  catch (e) {
    if (e.status === 402) { $('#main').innerHTML = `<div class="view">${panel('Subscription required', 'lock', `<p>${esc(e.message)}</p><p>Open Settings → Subscription to see your invoices, or contact support.</p>`)}</div>`; }
    else if (e.status !== 401) $('#main').innerHTML = `<div class="view">${errBox(e)}</div>`;
  }
  window.scrollTo({ top: 0 });
}
const VIEWS = {}, AFTER = {};
const rerender = async () => { const y = window.scrollY; await route(); window.scrollTo({ top: y }); };

/* ---------- login ---------- */
function showLogin(msg = '') {
  $('#app').hidden = true; $('#login').hidden = false;
  $('#login').innerHTML = `<div class="loginwrap card"><div class="lart">${pharmacist()}</div><form id="lf" class="lform"><div style="display:flex;gap:10px;align-items:center">${logo(46)}<div><b style="font-size:28px;font-weight:800;letter-spacing:-.6px">Pharmetix</b><div class="muted" style="font-size:12px;font-weight:600">Smart Pharmacy. Healthy India.</div></div></div>
  <div class="fld"><label for="le">Email</label><input id="le" type="email" autocomplete="username" required></div>
  <div class="fld"><label for="lp">Password</label><input id="lp" type="password" autocomplete="current-password" required></div>
  <p id="lerr" role="alert" style="color:var(--red);margin:0">${esc(msg)}</p><button class="btn pri" style="width:100%;padding:13px">Sign in</button>
  <p class="demo"><b>DEMO</b><span>Demo workspace with invented medicines (fictional brands). Demo logins use password <code>Demo@12345!</code>: owner@demo.local, pharmacist@demo.local, billing@demo.local, inventory@demo.local, accountant@demo.local, admin@pharmetix.local (platform admin). Change these before any real use.</span></p></form></div>`;
  $('#lf').onsubmit = async e => {
    e.preventDefault();
    try { const r = await fetch(API + '/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: $('#le').value, password: $('#lp').value }) }); const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof j.error === 'string' ? j.error : 'Sign-in failed'); S.token = j.access_token; sessionStorage.setItem('pmx_token', S.token); boot(); }
    catch (x) { $('#lerr').textContent = x.message; }
  };
}

async function boot() {
  if (!S.token) return showLogin();
  try {
    S.me = await api('/auth/me');
    if (S.me.role !== 'platform_admin') { S.branches = await api('/branches'); S.branch = S.me.branch_id || (S.branches[0] && S.branches[0].id); }
  } catch (e) { if (e.status !== 401) showLogin(e.message); return; }
  $('#login').hidden = true; $('#app').hidden = false; $('#shelfTop').innerHTML = shelf(900, 90, 7); $('#logo').innerHTML = logo(40);
  $('#avatar').innerHTML = ic('user');
  if (!location.hash) location.hash = '#' + (NAVS[S.me.role] || ['dashboard'])[0];
  route();
}

/* ---------- global events ---------- */
const ACTS = {};
document.addEventListener('click', e => {
  const sc = e.target.closest('[data-scrim]'); if (sc && e.target === sc) return closeModal();
  const b = e.target.closest('[data-act]'); if (!b) { const m = $('#umenu'); if (m && !e.target.closest('.user')) m.hidden = true; return; }
  const a = b.dataset.act;
  if (a === 'close') return closeModal();
  if (a === 'nav') return nav(b.dataset.v);
  if (a === 'tab') { S.extra['tab_' + b.dataset.g] = b.dataset.k; return rerender(); }
  if (a === 'usermenu') { const m = $('#umenu'); m.hidden = !m.hidden; m.innerHTML = `<p>${esc(S.me.email)}</p><button data-act="logout">Sign out ${ic('power')}</button>`; return; }
  if (a === 'logout') { sessionStorage.removeItem('pmx_token'); S.token = ''; S.me = null; S.cart = []; return showLogin(); }
  if (ACTS[a]) ACTS[a](b, e);
});
window.addEventListener('hashchange', route);
