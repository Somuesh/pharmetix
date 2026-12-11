# API
Interactive documentation: run the server and open `/docs` (Swagger) or `/openapi.json`. All routes are under `/api`; send `Authorization: Bearer <token>` from `POST /api/auth/login`.

| Area | Endpoints |
|---|---|
| Auth/workspace | `POST /auth/login`, `GET /auth/me`, `POST /users`, `GET/POST /branches`, `GET /audit` |
| Medicines | `GET/POST /medicines`, `PATCH /medicines/{id}`, `POST /medicines/{id}/archive`, `GET /medicines/search?q=` (typo tolerant) |
| Alternatives | `GET /alternatives?medicine_id=` or `?q=` |
| Import/export | `POST /import/medicines?commit=`, `POST /import/opening-stock?commit=`, `GET /export/medicines` |
| Inventory | `GET /inventory`, `GET /inventory/ledger`, `POST /inventory/adjust`, `/inventory/count`, `/inventory/transfer` |
| Purchase | `GET/POST /suppliers`, `POST /purchases` (optional `po_id`), `POST /purchase-returns`, `POST /suppliers/{id}/payments`, `GET/POST /purchase-orders`, `POST /purchase-orders/{id}/status`, `GET /purchase/reorder-suggestions` |
| Sales | `GET/POST /customers`, `POST /safety/check`, `POST /sales`, `GET /sales`, `POST /sales/{id}/returns` |
| Accounting | `GET /accounting/gst`, `/accounting/pnl`, `/accounting/daybook`, `GET/POST /expenses`, `POST /customers/{id}/payments`, `GET /finance/reconcile` |
| Dashboard | `GET /dashboard` |
| Assistant | `POST /assistant/ask` (Enterprise `ai` feature) |
| Subscription | `GET /subscription`, `GET/POST /subscription/tickets` |
| Medicine data | `GET /search/medicines`, `POST /alternatives/external`, `GET /providers/presets`, `GET/POST/PATCH /providers`, `POST /providers/{id}/test`, `/providers/{id}/sync`, `POST /providers/import-file`, `GET/POST /providers/candidates`, `POST /providers/candidates/{id}/review`, `GET /providers/usage` |
| Platform admin | `POST/GET /admin/tenants`, `PATCH /admin/tenants/{id}/status`, `GET/PATCH /admin/plans`, `GET /admin/metrics`, `GET /admin/audit`, `POST /admin/tenants/{id}/plan`, `POST /admin/tenants/{id}/invoices`, `GET /admin/invoices`, `POST /admin/invoices/{id}/pay`, `/void`, `GET /admin/tickets`, `POST /admin/tickets/{id}/reply`, `GET /admin/api-usage`, `GET /admin/health` |

Errors are `{"error": ...}` with 401 (not signed in), 403 (role/branch/suspended), 404 (also used for another tenant's data), 409 (stock, expiry, duplicate, safety review needed), 422 (validation), 402 (plan branch limit or expired trial), 403 also when the plan lacks a feature.

Import file columns. Medicines: `name, brand, composition, strength, dosage_form, route, release, manufacturer, category, therapeutic_class, hsn, gst_pct, barcode, pack_size, mrp, purchase_price, selling_price, rx_class, reorder_level`. Opening stock: `barcode, batch_no, expiry_date (YYYY-MM-DD), mrp, purchase_rate, qty, mfg_date`. Call without `commit` first to get the validation report (valid, failed rows with reasons, duplicates), fix the file, then call with `commit=true`.
