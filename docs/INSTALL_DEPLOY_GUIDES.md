# Installation, deployment, admin and user guides
## Install
See `README.md`. Required env: `JWT_SECRET`, `DATABASE_URL`; `FIELD_ENCRYPTION_KEY` for provider keys; `APP_ENV=production` makes a missing `JWT_SECRET` fatal.
## Deploy (checklist)
1. Provision PostgreSQL 16 and set `DATABASE_URL`; run `alembic upgrade head` (the Docker command does this).
2. Put the API behind HTTPS (reverse proxy). Do not set `SEED_DEMO_DATA=true`.
3. Create the platform admin yourself (the seed script creates a demo one; do not use it in production). Create tenants via `POST /api/admin/tenants`.
4. Backups: compose includes a nightly `pg_dump` container writing to `./backups`. **A backup you have not restored is not a backup**: restore one into a scratch database regularly. Restore testing is not automated here.
5. Not included: Redis/background workers, private object storage for prescription uploads, monitoring, rate limiting, password reset, MFA, email. Add before launch.
## Admin guide
Use `/docs` as the admin console for now (there is no platform-admin UI). Onboard tenants, change status (`trial|active|suspended`), edit plans, read `/admin/metrics` and `/admin/audit`.
## Pharmacy user guide
* Sign in at `/`. **Billing**: add items (earliest-expiry batch is chosen), set quantity/discount (limit set per tenant), run *Check safety*, *Complete sale*. Prescription-only items need a prescription reference. High/Critical safety alerts need a pharmacist or owner to record a review.
* **Alternatives**: type a medicine (typos fine); use the three sections; add an in-stock brand alternative to the bill.
* **Inventory**: stock per batch with expiry status. Receive goods with `POST /purchases` (no screen yet), adjust/count/transfer via API.
* **Returns**: `POST /sales/{id}/returns` (pharmacist or owner) restores stock, issues a credit note number and books the refund.

## Added in the second release
* **Scheduled provider sync**: `python -m app.sync` (once) or `python -m app.sync --loop 6` (every 6 hours); the compose file runs it as service `sync` (untested here). It only stages candidates; nothing enters the catalogue without verification.
* **Medicine providers**: sign in as owner (Enterprise plan) -> Medicine Data -> Providers -> Connect. Use Test before Enable. Nothing is connected by default.
* **Pharmacist guide**: top search (`/`) finds medicines and external results; "Exact alternatives" shows same-composition brands you stock, cheapest first; billing runs safety checks automatically and a pharmacist records a review for serious alerts.
* **Platform admin**: sign in as `admin@pharmetix.local` (demo) or your own platform account; Pharmacies tab onboards tenants, Invoices tab records payments manually.
* Before real use: change all demo passwords, set `JWT_SECRET` and `FIELD_ENCRYPTION_KEY`, set `APP_ENV=production`, and delete demo data.
