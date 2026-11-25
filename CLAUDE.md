# CLAUDE.md — Biz-Assist

AI-powered business back-office for small businesses (South Africa first, then wider Africa/global).
One platform to quote, invoice, write, chase payments, report, and talk to customers on WhatsApp.

Visual reference: `Screenshot 2026-11-24 151509.png` in the project root (clean white cards, soft blue accent, KPI tiles, bar/donut/line charts, slide-over panels).

---

## 1. Product scope (MVP)

| # | Module | What the owner can do |
|---|--------|------------------------|
| 1 | **Quotes & Invoices** | Create quotes from line items/products, convert quote → invoice in one click, recurring invoices, credit notes, PDF export, branded templates, VAT (15%) on/off per business, payment link on invoice |
| 2 | **AI Writer** | Generate business proposals, cover letters, payment reminders, follow-ups, tenders/RFQ responses, price-increase notices. Uses business profile + customer + invoice context. Edit, save as template, export PDF/DOCX |
| 3 | **Customers & Debtors** | Customer CRM (contacts, notes, tags), statement of account, age analysis (Current / 30 / 60 / 90 / 120+ days), outstanding balance per customer, payment recording (EFT, cash, card, link), automated reminders |
| 4 | **Monthly Business Report** | Auto-generated monthly PDF + dashboard: revenue, collections, outstanding, top customers, top products, quote conversion rate, DSO, month-on-month & YoY trends, AI-written narrative summary with 3 recommendations |
| 5 | **WhatsApp** | Send quotes/invoices/statements/reminders via WhatsApp, two-way inbox per customer, approved message templates, delivery/read status, "Pay now" link in message |

Out of MVP (backlog): stock/inventory, payroll, bank feed import, multi-currency, POS, accountant portal, mobile app (PWA first).

---

## 2. Tech stack

**Frontend** (`/frontend`)
- Next.js 15 (App Router) + React 19 + TypeScript (strict)
- Tailwind CSS v4 + shadcn/ui (Radix primitives) + lucide-react icons
- TanStack Query (server state), React Hook Form + Zod (forms/validation)
- Recharts for charts; TanStack Table for data grids
- PWA-enabled (installable on Android phones — primary device for SA small business owners)

**Backend** (`/backend`)
- Python 3.12 + FastAPI + Pydantic v2
- SQLAlchemy 2.0 (async) + Alembic migrations
- PostgreSQL 16
- Background jobs: ARQ (Redis) for reminders, report generation, WhatsApp sends
- PDF: WeasyPrint (HTML/Jinja2 templates → PDF)
- Auth: JWT (access + refresh) with httpOnly cookies; optional Google sign-in

**Integrations**
- AI: Anthropic Claude API (`claude-sonnet-5-5` default, `claude-haiku-5-5` for short reminders). Key in env only.
- WhatsApp: Meta WhatsApp Business Cloud API (webhooks for inbound + status)
- Payments (links on invoices): Yoco and PayFast (SA); Stripe later for global
- Email fallback: Resend or SMTP

**Hosting**: Railway (frontend, backend, Postgres, Redis as separate services). Files (logos, PDFs) in S3-compatible storage (Cloudflare R2).

---

## 3. Repository layout

```
biz-assist/
├── CLAUDE.md
├── docker-compose.yml          # postgres, redis, backend, frontend for local dev
├── .env.example
├── docs/
│   ├── PRD.md                  # product requirements
│   ├── data-model.md
│   └── api.md
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/               # config, security, deps, tenancy
│   │   ├── models/             # SQLAlchemy models
│   │   ├── schemas/            # Pydantic schemas
│   │   ├── api/v1/             # routers: auth, business, customers, products,
│   │   │                       #   quotes, invoices, payments, ai, reports, whatsapp, webhooks
│   │   ├── services/           # business logic (numbering, totals, ageing, reports)
│   │   ├── integrations/       # claude.py, whatsapp.py, yoco.py, payfast.py, storage.py
│   │   ├── workers/            # ARQ jobs
│   │   └── templates/pdf/      # invoice.html, quote.html, statement.html, report.html
│   ├── alembic/
│   ├── tests/
│   └── pyproject.toml
└── frontend/
    ├── app/
    │   ├── (auth)/login, register, onboarding
    │   └── (app)/dashboard, quotes, invoices, customers, products,
    │             ai-writer, reports, whatsapp, settings
    ├── components/
    │   ├── ui/                 # shadcn components
    │   ├── charts/             # KpiTile, RevenueChart, AgeingBar, DonutStat
    │   ├── documents/          # LineItemEditor, DocumentPreview, StatusBadge
    │   └── layout/             # Sidebar, Topbar, SlideOver, CommandMenu
    ├── lib/                    # api client, formatters (ZAR, dates), zod schemas
    └── package.json
```

---

## 4. Data model (core tables)

All business tables carry `business_id` (multi-tenant) — **every query must filter by it**.

- `users` (id, email, name, phone, password_hash)
- `businesses` (id, name, trading_name, reg_no, vat_no, vat_registered, address, logo_url, bank_details, brand_color, invoice_prefix, quote_prefix, payment_terms_days, currency='ZAR')
- `memberships` (user_id, business_id, role: owner|admin|staff)
- `customers` (id, business_id, name, contact_person, email, phone_whatsapp, address, vat_no, tags, notes, credit_limit)
- `products` (id, business_id, name, description, unit, unit_price, vat_applicable, active)
- `quotes` / `invoices` (id, business_id, customer_id, number, status, issue_date, due_date/valid_until, subtotal, vat_total, total, amount_paid, balance, notes, terms, source_quote_id)
- `document_lines` (id, document_id, document_type, product_id, description, qty, unit_price, discount_pct, vat_rate, line_total)
- `payments` (id, business_id, invoice_id, customer_id, amount, method, reference, paid_at)
- `credit_notes`
- `ai_documents` (id, business_id, customer_id, kind, prompt_inputs jsonb, content_md, status)
- `whatsapp_messages` (id, business_id, customer_id, direction, wa_message_id, template_name, body, media_url, status, sent_at)
- `reminder_rules` (id, business_id, days_offset, channel, template)
- `monthly_reports` (id, business_id, period, metrics jsonb, narrative, pdf_url)
- `audit_log` (who did what, when)

Statuses — Quote: draft → sent → accepted | declined | expired → converted. Invoice: draft → sent → partially_paid → paid | overdue | void.

---

## 5. Business rules

- Money: store as `NUMERIC(14,2)`; never floats. Display as `R 12 345,67` style via a single `formatZAR()` helper (use `Intl.NumberFormat('en-ZA', {style:'currency', currency:'ZAR'})`).
- VAT: 15% default, only applied if `business.vat_registered`. A valid SA tax invoice must show: the words "Tax Invoice", supplier name/address/VAT no, customer name/address (and VAT no if > R5 000), invoice number, date, description, qty, VAT amount, total.
- Numbering: sequential per business, gap-free (`INV-000123`, `QUO-000045`), generated in a DB transaction with row lock.
- Dates in `Africa/Johannesburg`; display `24 Nov 2026`.
- Ageing buckets calculated from `due_date`.
- Sent/paid invoices are immutable — corrections via credit note.
- POPIA: store WhatsApp opt-in per customer; no marketing messages without opt-in; data export + delete per customer.

---

## 6. AI features (Claude)

All prompts live in `backend/app/integrations/prompts/` as versioned Jinja2 files. Never hard-code prompts in routers.

| Feature | Input context | Output |
|---------|---------------|--------|
| Proposal writer | business profile, customer, scope bullets, pricing (optional quote) | structured proposal markdown (exec summary, scope, timeline, pricing, terms) |
| Letter writer | letter type, recipient, key points, tone | formal letter markdown |
| Smart reminder | invoice, days overdue, payment history | short polite WhatsApp/email text (escalating tone by stage) |
| Quote from text | free text e.g. "paint 3 rooms, 2 coats, supply paint" | suggested line items (JSON, validated with Pydantic) |
| Monthly narrative | computed metrics JSON (never raw data) | 150-word summary + 3 actionable recommendations |
| Ask your business | natural-language question | answered from predefined, parameterised SQL metrics only (no free SQL generation) |

Rules: stream responses to the UI; user always reviews before sending; log token usage per business; support English first, then isiXhosa / Afrikaans / isiZulu output option.

---

## 7. Business intelligence — monthly report

KPIs (dashboard + PDF):
- Revenue invoiced, Cash collected, Outstanding total, Overdue total
- Collection rate = collected ÷ invoiced
- DSO (days sales outstanding)
- Quote conversion rate and average time to accept
- Average invoice value, number of active customers, new customers
- Top 5 customers and top 5 products by revenue
- Ageing chart (Current / 30 / 60 / 90 / 120+)
- 12-month revenue vs collections trend; MoM and YoY % change

Generated on the 1st of each month by a worker job; owner gets it on WhatsApp + email. Metrics are computed in `services/reports.py` (pure, unit-tested functions), then passed to Claude for narrative.

---

## 8. WhatsApp integration

- Meta Cloud API; webhook at `POST /api/v1/webhooks/whatsapp` (verify signature `X-Hub-Signature-256`).
- Outbound outside the 24-hour window must use approved templates: `invoice_sent`, `quote_sent`, `payment_reminder`, `payment_received`, `statement_sent`, `monthly_report`.
- Send PDFs as document messages with a "Pay now" link.
- Inbox UI: conversation list + thread per customer, with quick actions (send invoice, record payment).
- Per-business WhatsApp number via Embedded Signup (phase 2); MVP may use one platform number.

---

## 9. UI / UX design system

Follow the reference screenshot.

- Layout: left sidebar (collapsible, icon-only on tablet), top bar with search (Cmd/Ctrl+K command menu), notifications, business switcher, primary "+ New" button.
- Surfaces: page bg `#EEF2FB`, cards white, radius `16px`, soft shadow `0 1px 2px rgb(16 24 40 / .06), 0 4px 16px rgb(16 24 40 / .04)`, 1px border `#E6EAF2`.
- Colour tokens (CSS variables, light + dark):
  - `--primary #3B6EF6` · `--primary-soft #E8EEFE`
  - `--success #16A34A` (paid) · `--warning #F59E0B` (due soon) · `--danger #DC2626` (overdue) · `--muted #64748B`
  - Text `#0F172A` / secondary `#475569`
- Typography: Inter (UI), tabular numerals for all money (`font-variant-numeric: tabular-nums`). KPI value 28–32px semibold.
- Components: KPI tiles with sparkline + delta badge; status pills; slide-over panels for quick create/edit (as in screenshot); split view editor (form left, live PDF preview right); empty states with a clear first action.
- Mobile-first: every core flow (create invoice, send on WhatsApp, record payment) must work one-handed on a 360px wide screen.
- Accessibility: WCAG 2.2 AA, keyboard navigable, focus rings, never rely on colour alone for status.
- Charts: one accent colour per series, gridlines light, no 3D, always labelled axes and currency formatting.

---

## 10. Commands

```bash
# local
docker compose up -d db redis
cd backend && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload
cd backend && uv run arq app.workers.WorkerSettings
cd frontend && pnpm install && pnpm dev

# quality
cd backend && uv run ruff check . && uv run ruff format . && uv run mypy app && uv run pytest
cd frontend && pnpm lint && pnpm typecheck && pnpm test
```

Environment variables (see `.env.example`): `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `ANTHROPIC_API_KEY`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `YOCO_SECRET_KEY`, `PAYFAST_MERCHANT_ID`, `PAYFAST_MERCHANT_KEY`, `PAYFAST_PASSPHRASE`, `R2_*`, `NEXT_PUBLIC_API_URL`.

---

## 11. Coding conventions

- Backend: routers thin → services hold logic → models/schemas separate. Type hints everywhere. Money math with `Decimal` only.
- Frontend: server components by default; `"use client"` only where needed. All API calls through `lib/api.ts`. Zod schemas shared for form + response validation.
- Never commit secrets; `.env` is git-ignored.
- Every endpoint enforces tenant scoping via a `get_current_business` dependency.
- Tests required for: totals/VAT calc, numbering, ageing, report metrics, webhook signature check.
- Conventional commits (`feat:`, `fix:`, `chore:`).

---

## 12. Build order (milestones)

1. **Foundation** — repo scaffold, docker-compose, auth, onboarding (business profile, logo, bank details, VAT), app shell & design tokens.
2. **Customers & Products** — CRUD, import from CSV.
3. **Quotes & Invoices** — editor with live preview, PDF, numbering, quote→invoice, payments, statuses.
4. **Debtors** — ageing, statements, reminder rules + worker.
5. **Dashboard & Monthly Report** — KPIs, charts, PDF report, AI narrative.
6. **AI Writer** — proposals, letters, quote-from-text, templates.
7. **WhatsApp** — send documents, templates, webhooks, inbox.
8. **Payments** — Yoco/PayFast links + webhook auto-reconciliation.
9. **Launch** — pricing plans (Free / Starter / Pro), landing page, POPIA privacy policy, deploy to Railway.
10. **Team members** — invite by link (admin / staff), change roles, remove members, seats per plan.
11. **Bank statement import** — upload CSV/OFX statements, match incoming EFTs to open invoices (reference, amount, customer), owner confirms → payment recorded.
12. **Accountant portal** — read-only accountant role (free seat), output VAT summary per period, CSV exports of invoices, credit notes, payments and customers.

When starting work, read this file, then `docs/PRD.md` (create it in milestone 1 from section 1).
