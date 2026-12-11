// Browser end-to-end check. Needs a running seeded server on :8765 and Playwright (npm i playwright; npx playwright install chromium).
// Run: node frontend/tests/e2e.js   (it signs in as the demo users and exercises the main flows)
const { chromium } = require('playwright');
const OUT = (process.env.SHOT_DIR || '/tmp') + '/'; const errs = []; let step = 0;
const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) errs.push(m); };
(async () => {
  const b = await chromium.launch();
  async function login(email) {
    const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } }); const p = await ctx.newPage();
    p.on('pageerror', e => errs.push(email + ' pageerror ' + e.message));
    p.on('console', m => { if (m.type() === 'error' && !/ERR_TUNNEL|Failed to load resource/.test(m.text())) errs.push(email + ' console ' + m.text()); });
    await p.goto('http://localhost:8765/'); await p.fill('#le', email); await p.fill('#lp', 'Demo@12345!'); await p.click('#lf button'); await p.waitForSelector('#app:not([hidden])'); return p;
  }
  const txt = p => p.$eval('body', e => e.innerText);
  // ---- owner: search, alternatives, sale ----
  let p = await login('owner@demo.local');
  await p.fill('#q', 'Febrinil 650'); await p.waitForSelector('.sr-row', { timeout: 5000 });
  ok(/Febrinil 650/.test(await p.$eval('#sres', e => e.innerText)), 'unified search shows internal match');
  await p.click('.sr-row[data-act=srint]'); await p.waitForSelector('.dlg');
  ok(/SYNTHETIC DEMO/.test(await txt(p)), 'detail flags synthetic demo data');
  await p.click('[data-act=alts]'); await p.waitForSelector('text=Smart alternatives');
  const alt = await p.$eval('.dlg', e => e.innerText); ok(/Paracetamol 650/i.test(alt) && /Paraglo|Calmex|Tempro/.test(alt), 'alternatives show exact-composition brands'); await p.screenshot({ path: OUT + 'flow-alts.png' });
  await p.click('[data-act=close]');
  await p.fill('#q', 'Febrinil 650'); await p.waitForSelector('.sr-row'); await p.click('.sr-row[data-act=srint]'); await p.waitForSelector('.dlg'); await p.click('[data-act=addcart]');
  await p.waitForSelector('text=Complete sale'); await p.waitForTimeout(800);
  ok(/Bill items/.test(await txt(p)) && (await p.$$('[data-cart=qty]')).length === 1, 'item on bill');
  await p.fill('[data-cart=qty]', '3'); await p.dispatchEvent('[data-cart=qty]', 'change'); await p.waitForTimeout(600);
  await p.click('[data-act=checkout]'); await p.waitForSelector('.sheet', { timeout: 5000 }); await p.screenshot({ path: OUT + 'flow-invoice.png' });
  ok(/PMX|INV|-\d+/.test(await p.$eval('.sheet', e => e.innerText)) && /Total/.test(await txt(p)), 'sale completed, invoice shown');
  await p.click('.dlg .btn.pri'); // Done
  // ---- allergy + review flow as billing (cannot ack) then pharmacist ----
  let bp = await login('billing@demo.local'); await bp.evaluate(() => { location.hash = '#billing'; }); await bp.waitForSelector('#bc');
  await bp.fill('#q', 'Amoxil'); await bp.waitForSelector('.sr-row'); await bp.click('.sr-row[data-act=srint]'); await bp.waitForSelector('.dlg'); await bp.click('[data-act=addcart]'); await bp.waitForSelector('#bc');
  await bp.waitForTimeout(500);
  const opts = await bp.$$eval('#bc option', os => os.map(o => [o.value, o.textContent]));
  const allergic = opts.find(o => /penicillin/i.test(o[1])); ok(!!allergic, 'allergic customer exists in list');
  await bp.selectOption('#bc', allergic[0]); await bp.waitForTimeout(1200);
  ok(/allerg/i.test(await bp.$eval('#safety', e => e.innerText)), 'safety panel warns about allergy automatically'); await bp.screenshot({ path: OUT + 'flow-safety.png' });
  await bp.fill('#rx','RX-100'); await bp.click('[data-act=checkout]'); await bp.waitForTimeout(1000);
  ok(!(await bp.$('.sheet')), 'billing role cannot complete a High alert sale'); ok(/pharmacist must review/i.test(await txt(bp)), 'billing told a pharmacist must review');
  // pharmacist
  let ph = await login('pharmacist@demo.local'); await ph.evaluate(() => { location.hash = '#billing'; }); await ph.waitForSelector('#bc');
  await ph.fill('#q', 'Amoxil'); await ph.waitForSelector('.sr-row'); await ph.click('.sr-row[data-act=srint]'); await ph.waitForSelector('.dlg'); await ph.click('[data-act=addcart]'); await ph.waitForSelector('#bc');
  await ph.selectOption('#bc', allergic[0]); await ph.waitForTimeout(800); await ph.fill('#rx','RX-101'); await ph.click('[data-act=checkout]'); await ph.waitForSelector('#f_why', { timeout: 5000 });
  await ph.fill('#f_why', 'Allergy discussed; prescriber confirmed alternative not suitable'); await ph.click('#msave'); await ph.waitForSelector('.sheet', { timeout: 5000 });
  ok(/alert\(s\) recorded/.test(await txt(ph)), 'pharmacist review recorded and sale completes');
  // ---- owner: purchase flow ----
  await p.evaluate(() => { location.hash = '#purchase'; }); await p.waitForSelector('[data-act=newpo]');
  await p.click('[data-act=newpo]'); await p.waitForSelector('#lrows'); await p.click('#lsave'); await p.waitForSelector('text=Draft PO created').catch(() => { });
  await p.waitForTimeout(800); ok(/PO-/.test(await txt(p)), 'purchase order created');
  await p.click('[data-act=postatus][data-s=sent]'); await p.waitForTimeout(700); await p.waitForSelector('[data-act=receivepo][data-id]:not([data-id=""])');
  await p.click('[data-act=receivepo]:not([data-id=""])'); await p.waitForSelector('#ginv');
  await p.fill('#ginv', 'UI-INV-1'); const rows = await p.$$('#lrows tr'); ok(rows.length >= 1, 'GRN prefilled from PO');
  await p.fill('#lrows tr:first-child [data-k=batch_no]', 'UIB1'); await p.fill('#lrows tr:first-child [data-k=expiry_date]', new Date(Date.now() + 400 * 864e5).toISOString().slice(0, 10)); await p.fill('#lrows tr:first-child [data-k=rate]', '10'); await p.fill('#lrows tr:first-child [data-k=mrp]', '20');
  await p.click('#lsave'); await p.waitForTimeout(1000); ok(/received/i.test(await txt(p)), 'goods received against PO');
  // ---- accounting ----
  await p.evaluate(() => { location.hash = '#accounting'; }); await p.waitForSelector('text=Output GST'); await p.waitForTimeout(500);
  const g = await txt(p); ok(/NOT a GST return/.test(g), 'GST screen labelled not filing-ready'); ok(!/Output GST \(sales\)\s*₹0.00\s*\n/.test(g), 'GST shows output after the sale'); await p.screenshot({ path: OUT + 'flow-gst.png' });
  // ---- assistant ----
  await p.evaluate(() => { location.hash = '#assistant'; }); await p.waitForSelector('#cq'); await p.fill('#cq', 'cheaper alternative for Febrinil 650 Tablet'); await p.press('#cq', 'Enter'); await p.waitForSelector('text=Same composition', { timeout: 5000 }).catch(() => { });
  ok(/Source:/.test(await p.$eval('#chat', e => e.innerText)), 'assistant answers with a data source'); await p.screenshot({ path: OUT + 'flow-assistant.png' });
  // ---- medicine data ----
  await p.evaluate(() => { location.hash = '#providers'; }); await p.waitForSelector('[data-act=tab][data-k=cfg]'); await p.click('[data-act=tab][data-k=cfg]'); await p.waitForSelector('[data-act=addprov]');
  await p.click('[data-act=addprov]'); await p.waitForSelector('#f_preset'); await p.selectOption('#f_preset', 'rxnorm'); ok(/NLM|RxNorm/i.test(await p.$eval('#f_name', e => e.value)), 'preset fills RxNorm'); await p.screenshot({ path: OUT + 'flow-provider.png' });
  await p.click('#msave'); await p.waitForTimeout(800); ok(/RxNorm/.test(await txt(p)), 'provider saved');
  // ---- platform admin / accountant ----
  const ad = await login('admin@pharmetix.local'); for (const t of ['tenants', 'inv', 'plans', 'tix', 'ops']) { await ad.click(`[data-act=tab][data-k=${t}]`); await ad.waitForTimeout(600); ok(!/Request failed|403/.test(await ad.$eval('#main', e => e.innerText)), 'platform tab ' + t); }
  await ad.screenshot({ path: OUT + 'flow-admin.png' });
  ok(!(await ad.$('[data-act=nav][data-v=billing]')), 'platform admin sees no pharmacy screens');
  const ac = await login('accountant@demo.local').catch(() => null); if (ac) { ok(/Accounting/.test(await ac.$eval('#side', e => e.innerText)) && !/Billing/.test(await ac.$eval('#side', e => e.innerText)), 'accountant nav limited'); }
  await p.setViewportSize({ width: 390, height: 800 }); await p.evaluate(() => { location.hash = '#dashboard'; }); await p.waitForTimeout(800); await p.screenshot({ path: OUT + 'flow-mobile.png' });
  ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2), 'no horizontal page scroll on phone width');
  console.log('FAILURES', JSON.stringify(errs, null, 1)); await b.close();
})().catch(e => { console.log('SCRIPT ERROR', e.message.split('\n').slice(0, 6).join('\n'), JSON.stringify(errs)); process.exit(1); });
