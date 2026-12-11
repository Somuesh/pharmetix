# Test report
Environment: Python 3.13, SQLite. Command: `cd backend && python -m pytest -q`. Result at packaging time: **66 passed** (core 28, providers 20, purchasing 3, accounting 5, subscription/platform 5, assistant 5).

## Automated (pytest)
* **Core (28)**: composition parsing; auth; roles; tenant isolation; suspension; exact/brand/therapeutic alternatives; GST/totals; ledger; oversell/expiry; discount cap; Rx ref; idempotency; safety alert block and pharmacist review; allergy; returns; credit; count/adjust; branch limit; purchase receipt/payables; import; key encryption; dashboard.
* **Providers (20)**: all with mocked HTTP: validation, SSRF, key never exposed, plan gate, unified search, duplicate/possible-match, cache, retry/backoff, Retry-After, auth error not retried, circuit breaker + stale cache, sync, verification, reject, external alternatives with store stock, file import, RxNorm parsing, disabled provider not called, scheduled sync.
* **Purchasing (3)**: PO lifecycle with partial then full receipt, closed PO refused, permissions/validation, reorder suggestions.
* **Accounting (5)**: GST output ties to invoice GST; input GST from purchases; returns reduce output GST; expenses/P&L/daybook; credit-sale receivable collection; permissions and plan gate.
* **Subscription/platform (5)**: invoice generation without period overlap, pay once, void; trial expiry locks the workspace except subscription and tickets, paying reactivates; suspension; tickets; every `/api/admin/*` route refused to pharmacy owner and billing roles; plan feature flags.
* **Assistant (5)**: each intent answers from store data; alternatives only by composition; synthetic data flagged; unknown medicine/question not guessed; permission-aware and plan-gated.

**A real bug found by these tests:** the owner's wildcard permission also satisfied platform-admin checks. Fixed (`platform.*` permissions are never granted by the wildcard) and covered by a route-wide test.

## Migrations
`alembic upgrade head`, `downgrade 0001`, `upgrade head` on SQLite, including a database that already had provider/candidate rows (defaults verified); `alembic check` reports no drift.

## Browser end-to-end (`frontend/tests/e2e.js`, real Chromium against a live server)
26 checks pass (also run against a fresh unzip with a clean virtualenv, `alembic upgrade head`, seed and live uvicorn): unified search; synthetic flag; exact alternatives; sale and invoice; automatic allergy alert; billing role refused on a High alert; pharmacist review recorded; PO -> goods receipt; GST screen; assistant; provider preset and save; every platform-admin tab; accountant navigation limited; no horizontal scroll at phone width. The only console error is blocked Google Fonts in the offline sandbox (the app falls back to system fonts).

## Not tested
PostgreSQL and concurrent-sale races; Docker Compose build/run and the `sync` service; backup restore; **any live medicine provider**; load/performance; security penetration review; accessibility audit; Safari/Firefox; real-world large .xlsx imports; email/WhatsApp/payment integrations (not built).
**Requires keys/licences before real use:** a medicine data provider or licensed dataset, a licensed clinical interaction dataset, (optionally) an LLM for assistant wording, WhatsApp Business API, a payment gateway.
