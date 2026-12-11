# Pharmetix: Smart Pharmacy. Healthy India.

Multi-tenant pharmacy ERP. Modules: inventory + Smart Alternatives, medicine API provider layer, POS billing, purchase orders, accounting & GST reports, SaaS subscriptions and platform admin, rule-based assistant. See `docs/STATUS.md` for exactly what is and is not built and `docs/TEST_REPORT.md` for what was tested.

* `backend/` FastAPI + SQLAlchemy 2 + Alembic. All business logic (stock, GST, safety, alternatives) runs here.
* `frontend/` the connected single-page app in the approved Pharmetix design (`index.html`, `core.js`, `views1.js`, `views2.js`, `art.js`, CSS). The API serves it at `/`. `frontend/tests/e2e.js` is the browser check.
* `frontend/prototype.html` the approved pastel UI prototype (static, demo data, not connected to the API).
* `docs/` architecture, ER diagram, API, providers, alternatives, SaaS, install/deploy, user guides, status and test report.

## Run locally (no Docker, SQLite)
```bash
cd backend
pip install -r requirements.txt
export JWT_SECRET=$(python -c "import secrets;print(secrets.token_urlsafe(48))")
alembic upgrade head
python -m app.seed                 # SYNTHETIC demo data and demo accounts
uvicorn app.main:app --reload      # http://localhost:8000  (API docs: /docs)
python -m pytest -q                # 66 tests
```
Demo logins (password `Demo@12345!`): `owner@`, `pharmacist@`, `billing@`, `inventory@`, `accountant@demo.local`, and platform admin `admin@pharmetix.local`. Change or delete them before any real use.

## Run with Docker Compose (PostgreSQL)
```bash
cp .env.example .env     # fill POSTGRES_PASSWORD, JWT_SECRET, FIELD_ENCRYPTION_KEY
# set SEED_DEMO_DATA=true in .env only for a demo
docker compose up --build
```
Docker Compose was **not run** in the environment where this was written (no Docker available). See `docs/TEST_REPORT.md`.
