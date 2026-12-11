# Architecture

```
Browser ──HTTPS──> FastAPI (backend/app) ──SQLAlchemy──> PostgreSQL (SQLite for local/tests)
                     │  routers: auth_admin, catalog, stock, sales, reports
                     │  services: composition, ledger, catalog, alternatives, safety, sales, importer
                     └─ deps.py: JWT auth, role permissions, tenant/branch scoping, audit
```
Principles
* **Tenant isolation**: every business table has `tenant_id`; every query filters by the caller's tenant (taken from the token, never from the request). Tests prove another tenant gets 404/empty results.
* **Stock is a ledger**: `stock_movements` is append-only. On-hand = sum of movements. `ledger.move()` is the only writer and refuses negative stock. Batch rows are locked (`FOR UPDATE` on PostgreSQL) during sales.
* **Server-side money**: GST, discounts, totals, refunds are calculated with `Decimal` on the server. The browser only displays.
* **One transaction per business event**: a sale writes invoice, lines, ledger movements, cashbook entry, customer balance and audit event together, or nothing.
* **Deterministic clinical logic**: exact alternatives and safety rules are structured-data lookups. No LLM is involved anywhere: the assistant is rule-based intent routing over tenant data, and external providers supply only candidate data that a human verifies.

## ER diagram
```mermaid
erDiagram
  PLAN ||--o{ TENANT : has
  TENANT ||--o{ BRANCH : has
  TENANT ||--o{ USER : employs
  TENANT ||--o{ MEDICINE : owns
  MEDICINE ||--o{ MEDICINE_INGREDIENT : composed_of
  MEDICINE ||--o{ BATCH : stocked_as
  BRANCH ||--o{ BATCH : holds
  BATCH ||--o{ STOCK_MOVEMENT : ledger
  SUPPLIER ||--o{ PURCHASE_INVOICE : supplies
  SUPPLIER ||--o{ SUPPLIER_PAYMENT : paid
  CUSTOMER ||--o{ SALES_INVOICE : buys
  SALES_INVOICE ||--o{ SALES_LINE : contains
  BATCH ||--o{ SALES_LINE : sold_from
  SALES_INVOICE ||--o{ SALES_RETURN : returned_by
  TENANT ||--o{ FINANCE_ENTRY : cashbook
  TENANT ||--o{ AUDIT_EVENT : audited
  TENANT ||--o{ PROVIDER_CONFIG : configures
  TENANT ||--o{ EXTERNAL_CANDIDATE : stages
  INTERACTION_RULE
```
Migrations: `backend/alembic/versions/0001_initial_schema.py` (upgrade and downgrade tested on SQLite).

## Offline billing
Not implemented. The hook that exists: `client_ref` on `POST /api/sales` is an idempotency key, so a retried or replayed submission returns the original invoice and creates no duplicate (tested). A local queue, sync, conflict handling and sync-status UI still have to be built and tested before offline billing can be enabled.
