# Status against the development brief
Legend: **DONE** = built and covered by automated tests and/or the browser end-to-end script. **PARTIAL** = some of it. **NOT BUILT**. **UNTESTED** = written but never run here.

| Area | Status | Notes |
|---|---|---|
| Medicine master, batches, multi-batch stock, archive, CSV/XLSX import with dry run, export | DONE | structured composition; no product-image upload; .xlsx import is exercised only via the mapped-file test, not a large real file |
| Stock ledger, adjust, count, branch transfer, valuation | DONE | append-only, no negative stock |
| Low stock / near expiry / expired alerts and blocking | DONE | |
| Smart Alternatives (exact composition, brand, therapeutic flagged for review) | DONE | deterministic; `docs/ALTERNATIVES.md` |
| **Medicine API provider layer** | DONE (mocked) | configurable adapters, encrypted keys, SSRF guard, cache, retry, circuit breaker, unified search, matching, verification queue, scheduled sync, file import. **No live provider was tested.** See `PROVIDERS.md` |
| External search -> exact alternatives against store stock/batch/expiry/MRP/price | DONE | `POST /alternatives/external`, shown in the top search |
| Billing/POS: batch pick, discount cap, server GST, customers, Rx ref, safety review gate, payments, returns, credit notes, idempotency | DONE | |
| Hold/resume, quotations, thermal print, WhatsApp share, offline billing | NOT BUILT | browser print of the invoice only |
| **Purchase orders** (draft/sent/partial/received/cancelled), goods receipt against PO, reorder suggestions | DONE | suggestions are rule-based (30-day sales, 2x reorder level minimum) |
| Suppliers, purchase receipt, input GST lines, payables, supplier payments, purchase returns | DONE | |
| **Accounting & GST**: expenses, daybook by payment mode, customer receipts, GST output vs input by rate (net of returns), P&L with COGS, reconcile | DONE | management reports. **Not a GST return; no GSTR export, e-invoice, e-way bill or bank ledger.** Have a CA validate |
| Customers: profile, allergies, receivable, collection | PARTIAL | no prescription upload, history screens, loyalty, refill reminders |
| Safety checks | PARTIAL | **3 synthetic demo rules only**. Needs a licensed clinical dataset before real use |
| **AI Pharmacy Assistant** | DONE (rule-based) | permission-aware intent routing over the store's own data; plan-gated; labelled "no AI model". **No LLM is used or connected**; unrecognised questions get a menu, not a guess |
| **SaaS**: subscription invoices (GST configurable `SAAS_GST_PCT`, default 18 - confirm), manual mark-paid/void, trial expiry lock (402), suspension, plan feature gating, tickets, API-usage view, health, platform audit | DONE | **No payment gateway**: payments are recorded by the platform admin |
| Auth, RBAC, tenant isolation, branch scope, audit | DONE | no MFA, password reset or email invitations |
| **Frontend** (approved Pharmetix design) | DONE (vanilla JS SPA) | login, dashboard, billing with unified search/alternatives/safety, medicines, inventory, purchase, customers, accounting, medicine data, assistant, settings, platform admin. Not Next.js/TypeScript/Tailwind. Not an accessibility-audited or fully mobile-optimised UI (phone width has no horizontal scroll) |
| Alembic migrations | DONE | `0001`, `0002` upgrade/downgrade tested on SQLite incl. a populated DB |
| PostgreSQL, Docker Compose, backup restore | **UNTESTED** | no Docker/Postgres in the build environment; `FOR UPDATE` locking is a no-op on SQLite |
| Object storage (prescriptions, images), Redis/workers, MFA, email/SMS/WhatsApp sending, payment gateway | NOT BUILT | |
