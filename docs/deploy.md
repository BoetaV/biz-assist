# Deploying Biz-Assist to Railway

Five services in one Railway project, one environment per stage (`staging`, `production`).

| Service    | Source                     | Config file                        |
|------------|----------------------------|------------------------------------|
| `backend`  | repo, root dir `backend`   | `backend/railway.json`             |
| `worker`   | repo, root dir `backend`   | `backend/railway.worker.json`      |
| `frontend` | repo, root dir `frontend`  | `frontend/railway.json`            |
| `Postgres` | Railway Postgres 16        | –                                  |
| `Redis`    | Railway Redis              | –                                  |

For the `worker` service, set **Settings → Config-as-code → Railway config file** to
`/backend/railway.worker.json`. Migrations run once per deploy as the backend's pre-deploy
command; the worker never runs them.

Only `frontend` gets a public domain. The browser talks only to the frontend, which proxies
`/api/v1/*` and `/media/*` to the backend over Railway's private network. That keeps the
auth cookies first-party.

## Deploying from this folder

`scripts/deploy.sh [development|production]` uploads and builds the API, worker and web app in
that order and prints each deployment's status. Lessons from the first deploy (25 Nov 2026):

- Uploads with `railway up --path-as-root` did **not** apply the `railway.json` files, so the
  settings are set on each service instead (Settings → Deploy, or `serviceInstanceUpdate`):
  `dockerfilePath = Dockerfile` (otherwise a redeploy falls back to Railpack and fails),
  the start commands, the API's pre-deploy migration and the healthchecks below.
  Keep the JSON files in step with them; they document the intended settings.
- The API must listen on `0.0.0.0`: binding to `::` is IPv6-only in the container and the
  healthcheck fails.
- `${{backend.RAILWAY_PRIVATE_DOMAIN}}` is empty until the API has deployed once, so the web
  app's `NEXT_PUBLIC_API_URL` is set literally to `http://backend.railway.internal:8000`.

## Variables

**backend** and **worker** (share them with a Railway shared variable group):

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` (secure cookies, no `/docs`, live PayFast billing) |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (the app adds `+asyncpg`) |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` |
| `JWT_SECRET` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SECRETS_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. **Back it up: losing it makes every connected Yoco/PayFast key unreadable.** |
| `FRONTEND_URL` | `https://app.your-domain.co.za` |
| `CORS_ORIGINS` | `["https://app.your-domain.co.za"]` |
| `ANTHROPIC_API_KEY` | AI features |
| `WHATSAPP_*` | see `.env.example`; webhook URL `https://<frontend>/api/v1/webhooks/whatsapp` |
| `PAYFAST_MERCHANT_ID`, `PAYFAST_MERCHANT_KEY`, `PAYFAST_PASSPHRASE` | the platform's PayFast account (plan billing) |
| `R2_*` | **required in production**: Railway's disk is wiped on every deploy, so logos must live in R2 |

**frontend**:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | `http://backend.railway.internal:8000` (set `PORT=8000` on the backend). It's read at **build** time (the proxy rewrites are compiled in), so redeploy the frontend if it changes. |

## First deploy checklist

1. Create the project, Postgres and Redis; add the three services with the root directories above.
2. Set the variables, then deploy `backend` first (it migrates the database), then `worker`, then `frontend`.
3. Add the custom domain to `frontend`, and point DNS at it.
4. `GET https://<domain>/api/v1/plans` should return the three plans.
5. PayFast: subscriptions need **recurring billing** switched on for the merchant account, and the
   passphrase set in the PayFast dashboard must match `PAYFAST_PASSPHRASE`. Test with
   `PAYFAST_BILLING_SANDBOX=true` and sandbox merchant details on staging first.
6. Meta: set the WhatsApp webhook to `https://<domain>/api/v1/webhooks/whatsapp` with
   `WHATSAPP_VERIFY_TOKEN`, and subscribe to `messages`.
7. Fill in the company details in `frontend/lib/company.ts` (shown in the privacy policy and footer).
8. Sign up, send yourself an invoice on WhatsApp, pay it with a test card, and confirm it reconciles.

## Operations

- Worker crons (UTC): reminders 06:00 daily, monthly reports 05:00 on the 1st.
- Enable Railway's Postgres backups; keep `SECRETS_KEY` and `JWT_SECRET` in a password manager.
- Rolling back code is safe; rolling back a migration is manual: `uv run alembic downgrade -1`
  from a one-off shell on the backend service.
