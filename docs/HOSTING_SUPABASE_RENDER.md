# Hosting Pharmetix: GitHub + Supabase (database) + Render (app)

**Honest status:** the app has been tested on SQLite only. PostgreSQL, Docker and this hosting path have not been run by the author. Do the first deployment with demo data (step 7) and run through the checklist before real pharmacy data goes in.

Architecture: one Render web service (Docker) runs the API and serves the frontend at `/`; Supabase provides only the PostgreSQL database.

## 1. Put the code on GitHub
1. Create a **private** repository at github.com -> New (no README).
2. In the unzipped project folder:
```bash
git init -b main
git add .
git commit -m "Pharmetix"
git remote add origin https://github.com/<you>/pharmetix.git
git push -u origin main
```
3. Check that `.env` and any `*.db` file are NOT in the repo (`.gitignore` excludes them). Never commit secrets.

## 2. Create the Supabase project
1. supabase.com -> New project. Choose the region nearest your users (for India, Mumbai if offered) and **set a strong database password** (save it).
2. Wait until it is ready, then click **Connect** (top bar) and copy the **Session pooler** connection string. It looks like
   `postgresql://postgres.<project-ref>:[YOUR-PASSWORD]@aws-0-<region>.pooler.supabase.com:5432/postgres`
   * Use the **Session pooler (port 5432)**. The "Direct connection" is IPv6-only on many plans and may not be reachable from Render; the Transaction pooler (6543) is not suitable for migrations.
3. Convert it for SQLAlchemy: change the start from `postgresql://` to `postgresql+psycopg://`, and put your real password in. If the password has special characters (`@ : / # ?`) URL-encode them (`@` -> `%40`). Final form:
   `postgresql+psycopg://postgres.<project-ref>:<PASSWORD>@aws-0-<region>.pooler.supabase.com:5432/postgres`

## 3. Lock the tables away from Supabase's public API (important)
Supabase exposes tables in the `public` schema through its Data API using the public "anon" key. Pharmetix talks to the database directly and does not use that API, so turn it off for these tables. After the first deploy has created the tables (step 6), open **SQL Editor** and run:
```sql
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname='public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.tablename);
  END LOOP; END $$;
```
With RLS enabled and no policies, the anon/authenticated API roles can read nothing; the backend connects as the `postgres` role, which bypasses RLS. (Also acceptable: Project Settings -> Data API -> disable it.) Re-run this after any future migration that adds tables.

## 4. Generate secrets (on your computer)
```bash
python -c "import secrets;print(secrets.token_urlsafe(48))"                                # JWT_SECRET
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"   # FIELD_ENCRYPTION_KEY
```
Keep both in a password manager. **Losing FIELD_ENCRYPTION_KEY makes stored provider API keys unreadable; changing JWT_SECRET signs everyone out.**

## 5. Create the Render web service
1. render.com -> New -> **Web Service** -> connect GitHub -> pick the repo. (Or New -> Blueprint to use the included `render.yaml`.)
2. Settings: **Language/Runtime: Docker**; **Dockerfile path** `./backend/Dockerfile`; **Docker build context** `.` (repo root: the Dockerfile copies both `backend/` and `frontend/`); **Health check path** `/api/health`.
3. Instance type: a paid instance for real use. Free instances spin down when idle and the first request is slow.
4. Environment variables:

| Key | Value |
|---|---|
| `APP_ENV` | `production` |
| `DATABASE_URL` | the `postgresql+psycopg://...` string from step 2 |
| `JWT_SECRET` | from step 4 |
| `FIELD_ENCRYPTION_KEY` | from step 4 |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | your platform-admin login (password 10+ chars). Creates the plans and admin on first start |
| `SEED_DEMO_DATA` | `false` (use `true` only for the first trial run, step 7) |
| `SAAS_GST_PCT` | `18` (confirm with your CA) |

Render supplies `PORT` automatically; the container listens on it.

## 6. Deploy
Click **Create Web Service**. On every start the container runs `alembic upgrade head` (creates/updates all tables), then `python -m app.bootstrap` (plans + admin, idempotent), then the server. Watch **Logs** for "Application startup complete". Open the `https://<name>.onrender.com` URL and sign in with `ADMIN_EMAIL`. Then run the RLS SQL from step 3.

## 7. First-run checklist (do with demo data first)
1. Optionally set `SEED_DEMO_DATA=true` for one deploy to get the synthetic demo pharmacy, check billing/purchase/GST screens, then **delete the demo data**: simplest is a fresh Supabase database (Project Settings -> reset) with `SEED_DEMO_DATA=false`. Demo accounts use a public password and must never stay on a live system.
2. Platform Admin -> Pharmacies -> **Onboard pharmacy** (creates the tenant, branch and owner login). Plans -> prices are placeholders; set yours.
3. Log in as that owner and add real medicines (Medicines -> Import file) and opening stock (Inventory -> Import opening stock).
4. Test: one sale, one return, one purchase receipt, GST screen, a deliberate wrong password.
5. Custom domain: Render -> Settings -> Custom Domains (HTTPS is automatic).

## 8. Updating, backups, operations
* **Update:** `git push` to `main`; Render rebuilds and redeploys (migrations run automatically). Take a Supabase backup before releases that add migrations.
* **Backups:** Supabase's automatic backups depend on your plan (free has none you can restore from on demand; paid plans include daily backups, point-in-time recovery is an add-on). For a pharmacy, use a paid plan **and** periodically export with `pg_dump` using the same session-pooler string. A backup you have never restored is untested.
* **Scheduled medicine sync:** only needed if you configure providers with sync terms. Add a Render **Background Worker** (Docker, same image, start command `python -m app.sync --loop 6`, same env vars).
* **Costs/limits:** check current Supabase and Render pricing and limits yourself; they change.
* **Security:** keep the GitHub repo private, enable 2FA on GitHub/Supabase/Render, restrict who has dashboard access, never paste secrets in issues or chat.

## 9. Troubleshooting
| Symptom | Likely cause |
|---|---|
| `could not translate host name` / network unreachable | used the Direct connection; switch to the Session pooler string |
| `password authentication failed` | wrong password, or special characters not URL-encoded; username must be `postgres.<project-ref>` on the pooler |
| `ModuleNotFoundError: psycopg2` / dialect errors | `DATABASE_URL` must start with `postgresql+psycopg://` |
| `JWT_SECRET must be set in production` | missing env var |
| Blank page / 404 at `/` | Dockerfile path or build context wrong (context must be the repo root) |
| First request very slow | free instance waking up |
| Provider keys stop working after redeploy | `FIELD_ENCRYPTION_KEY` changed |
