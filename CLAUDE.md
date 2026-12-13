# CLAUDE.md — Biz-Assist

AI-powered business back-office for small businesses (South Africa first, then wider Africa/global).
One platform to quote, invoice, write, chase payments, report, and talk to customers on WhatsApp.

Visual reference: `Screenshot 2026-11-24 151509.png` in the project root (clean white cards, soft blue accent, KPI tiles, bar/donut/line charts, slide-over panels).

---

## 1. Product scope (MVP)

| # | Module | What the owner can do |
|---|--------|------------------------|
| 1 | **Quotes & Invoices** | Create quotes from line items/products, convert quote → invoice in one click, recurring invoices, credit notes, PDF export, branded templates, VAT (15%) on/off per business, payment link on invoice |
| 2 | **AI Writer** | Generate business proposals, cover letters, payment reminders, follow-ups, quotation and RFQ responses (generic, self-service), price-increase notices. Uses business profile + customer + invoice context. Edit, save as template, export PDF/DOCX |
| 3 | **Customers & Debtors** | Customer CRM (contacts, notes, tags), statement of account, age analysis (Current / 30 / 60 / 90 / 120+ days), outstanding balance per customer, payment recording (EFT, cash, card, link), automated reminders |
| 4 | **Monthly Business Report** | Auto-generated monthly PDF + dashboard: revenue, collections, outstanding, top customers, top products, quote conversion rate, DSO, month-on-month & YoY trends, AI-written narrative summary with 3 recommendations |
| 5 | **WhatsApp** | Send quotes/invoices/statements/reminders via WhatsApp, two-way inbox per customer, approved message templates, delivery/read status, "Pay now" link in message |

Out of MVP (backlog): stock/inventory, payroll, live bank feeds (open banking), multi-currency, POS, native mobile app (PWA first).

### 1a. Extended services (agreed Dec 2026 — these are the differentiators; build after MVP)

| # | Module | What it does |
|---|--------|--------------|
| 6 | **Delivery notes & proof of delivery (POD)** | Delivery note generated from invoice/order with a **QR code** (DN number + signed token). Two capture paths: (a) **digital** — driver opens a WhatsApp link (no app), customer signs on screen, photo + GPS + timestamp; (b) **paper** — driver photographs the signed note and sends it to the business WhatsApp number → webhook decodes QR → auto-links to DN/invoice. OCR checks signature present and hand-altered quantities. Customer gets a `delivery_confirmation` template (Received ✅ / Problem ⚠️) |
| 7 | **Three-way matching ("closed order")** | An order is only **closed** when invoice ↔ delivered DN ↔ payment all match. Short delivery → auto **draft credit note**. Exceptions go to a "Needs attention" queue; everything else is automatic |
| 8 | **Bank statement reconciliation** | Upload CSV/PDF/OFX statements (parsers for FNB, Standard Bank, Absa, Capitec, Nedbank). Match credits to open invoices by invoice reference → exact amount → customer name + date proximity, with a confidence score: high = auto-mark paid, medium = "Please confirm", low = unmatched. Debits linked to paid invoices are flagged as possible **chargebacks/reversals**. Unmatched items feed P&L / cash-flow in the monthly report. Every invoice carries a short payment reference (e.g. `INV-1042`) |
| 9 | **Refunds, chargebacks & reversals** | Refund button → Yoco Refund API / PayFast Refunds API; reopen invoice or issue credit note only after `refund.succeeded`. Manual **"Payment reversed / chargeback"** action (no chargeback webhook exists) reopens the invoice and restores the debtor balance. Evidence bundle (quote acceptance, signed DN, WhatsApp thread) linked to each invoice |
| 10 | **Accountant pack** | Month-end / year-end export: trial balance (from a simple chart of accounts), income statement, debtors age analysis, sales & VAT summary, reconciled bank statement, supporting documents (ZIP). Later: read-only accountant seat and Sage/Xero export |
| 11 | **Audit trail & certified export** | Append-only `document_events` (created/edited/sent/viewed/paid/delivered) with hash chain. "Document history report" PDF with verification code for disputes. Issued documents immutable |
| 12 | **Data ownership & offboarding** | Cancel anytime → account goes **read-only for 60 days** → one-click **full export** (PDFs, CSV/XLSX, attachments, accountant pack) → **deletion** (incl. rolling backup expiry) + deletion confirmation email. Optional paid **Archive plan** (read-only 5–7 years). Export available at any time, not only on exit |
| 13 | **Legal hold & disclosure** | Platform-admin can place a legal hold on a business/document set (overrides deletion). Disclosure of client data only to the client, with written consent, or under legal compulsion — every release logged. See `docs/legal-compliance.md` |
| 14 | **Trust & Compliance page** | Public page: company reg no, tax/VAT status, registered Information Officer, PAIA manual, operator agreement download, hosting & security summary, data-ownership promise |

Full legal/compliance requirements: **`docs/legal-compliance.md`** (read before touching auth, data export/delete, payments, WhatsApp or hosting).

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

Extended-services tables:
- `delivery_notes` (id, business_id, invoice_id, customer_id, number, status, qr_token, printed_at, delivered_at, gps_lat, gps_lng, signed_by_name, signature_url, photo_urls, customer_confirmed_at, exception_reason)
- `delivery_note_lines` (id, delivery_note_id, document_line_id, qty_ordered, qty_delivered)
- `bank_accounts` (id, business_id, bank, account_mask) — never store full account numbers in logs
- `bank_statements` (id, business_id, bank_account_id, period_start, period_end, source_file_url, parser, imported_at)
- `bank_transactions` (id, business_id, statement_id, txn_date, description, reference, amount, direction, balance, match_status, matched_payment_id, confidence)
- `refunds` (id, business_id, payment_id, provider, provider_refund_id, amount, status, reason)
- `payment_reversals` (id, business_id, payment_id, kind: chargeback|bank_reversal, amount, reported_at, notes, evidence_urls)
- `ledger_accounts` / `ledger_entries` (simple chart of accounts + double-entry postings generated from invoices, payments, credit notes, bank lines → trial balance)
- `document_events` (id, business_id, document_type, document_id, event, actor_id, ip, occurred_at, payload jsonb, prev_hash, hash) — append-only
- `consents` (id, business_id, customer_id, channel, purpose, granted_at, revoked_at, source)
- `data_exports` (id, business_id, requested_by, kind, file_url, expires_at)
- `account_lifecycle` (business_id, status: active|read_only|archived|deleted, cancelled_at, delete_after, deleted_at, deletion_certificate_sent_at)
- `legal_holds` (id, business_id, scope jsonb, reason, placed_by, placed_at, released_at)
- `disclosure_log` (id, business_id, requester, legal_basis, scope, released_at, released_by)

Statuses — Quote: draft → sent → accepted | declined | expired → converted. Invoice: draft → sent → partially_paid → paid | overdue | void (+ `reopened` after refund/reversal). Delivery note: draft → issued → out_for_delivery → delivered | partially_delivered | disputed. Order closure: `closed` = invoice paid **and** DN delivered (qty matched or credit note issued).

---

## 5. Business rules

- Money: store as `NUMERIC(14,2)`; never floats. Display as `R 12 345,67` style via a single `formatZAR()` helper (use `Intl.NumberFormat('en-ZA', {style:'currency', currency:'ZAR'})`).
- VAT: 15% default, only applied if `business.vat_registered`. A valid SA tax invoice must show: the words "Tax Invoice", supplier name/address/VAT no, customer name/address (and VAT no if > R5 000), invoice number, date, description, qty, VAT amount, total.
- Numbering: sequential per business, gap-free (`INV-000123`, `QUO-000045`), generated in a DB transaction with row lock.
- Dates in `Africa/Johannesburg`; display `24 Nov 2026`.
- Ageing buckets calculated from `due_date`.
- Sent/paid invoices are immutable — corrections via credit note.
- POPIA: store WhatsApp opt-in per customer; no marketing messages without opt-in; data export + delete per customer.
- Payment reality: a payment is only "paid" after a **verified** webhook (Yoco signature / PayFast ITN 4 checks) or owner-confirmed bank match — never on redirect/return URL. Refunds and reversals reopen the invoice.
- Counterparty isolation: if two Biz-Assist businesses trade with each other, each sees only its own copy. No cross-tenant lookups, ever.
- Legal hold beats deletion: offboarding/deletion jobs must skip anything under an active `legal_holds` row.
- Retention: the platform deletes on exit; the **client** keeps statutory records (SARS 5 yrs, Companies Act 7 yrs) via export or Archive plan — say this in UI at cancellation.
- Personal data in logs: mask phone numbers, emails and bank details.
- **No tender services**: no government-tender templates, tender discovery/alerts, tender consulting or success fees, and no marketing about winning government contracts. The AI writer stays generic and self-service; Biz-Assist staff never write, review or price a client's bid.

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
- Additional templates: `delivery_note_sent`, `delivery_confirmation` (quick-reply buttons Received / Problem), `refund_processed`.
- Inbound media (photo of signed delivery note) → download via media API → decode QR → attach to DN → OCR checks → status update or "Needs attention".

## 8a. Payments integration

- **Yoco Checkout API**: `POST https://payments.yoco.com/api/checkouts` (amount in cents, min R2) → `redirectUrl` on invoice/WhatsApp. Register webhook `POST https://payments.yoco.com/api/webhooks` once; store returned secret (`YOCO_WEBHOOK_SECRET`, shown once). Verify Standard Webhooks signature (HMAC-SHA256 over `{webhook-id}.{webhook-timestamp}.{raw body}`), dedupe on `webhook-id`. Events: `payment.succeeded`, `payment.failed`, `refund.succeeded`, `refund.failed`. Refund: `POST /api/checkouts/{id}/refund`.
- **PayFast**: signed redirect with `return_url`, `cancel_url`, `notify_url`. ITN handler must: (1) verify signature with passphrase, (2) check source IP is PayFast, (3) check amount matches invoice, (4) server-confirm via `/eng/query/validate`. Sandbox first. Refunds via dashboard / Refunds API.
- Each business uses **its own** merchant keys (stored encrypted, per business) so funds settle to the client, never to Biz-Assist. Card data never touches our servers (hosted checkout only).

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

Environment variables (see `.env.example`): `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `ANTHROPIC_API_KEY`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `YOCO_SECRET_KEY`, `PAYFAST_MERCHANT_ID`, `PAYFAST_MERCHANT_KEY`, `PAYFAST_PASSPHRASE`, `R2_*`, `NEXT_PUBLIC_API_URL`, `YOCO_WEBHOOK_SECRET`, `FIELD_ENCRYPTION_KEY` (per-business merchant keys), `QR_SIGNING_SECRET`.

---

## 11. Coding conventions

- Backend: routers thin → services hold logic → models/schemas separate. Type hints everywhere. Money math with `Decimal` only.
- Frontend: server components by default; `"use client"` only where needed. All API calls through `lib/api.ts`. Zod schemas shared for form + response validation.
- Never commit secrets; `.env` is git-ignored.
- Every endpoint enforces tenant scoping via a `get_current_business` dependency.
- Tests required for: totals/VAT calc, numbering, ageing, report metrics, webhook signature check, PayFast ITN validation, refund/reversal state changes, bank-statement parsers (one fixture per bank), match scoring, QR token sign/verify, three-way closure, hash-chain integrity, tenant isolation, legal-hold-blocks-deletion, full export completeness.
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
13. **Delivery notes + QR** — DN from invoice, PDF with signed QR, WhatsApp photo intake + QR decode, customer confirmation template. *(Build first of the extended set — hardest to copy, easiest to demo.)*
14. **Three-way matching** — closed-order logic, short-delivery draft credit notes, "Needs attention" queue.
15. **Bank reconciliation v2** — PDF statement parsers per SA bank, confidence scoring, chargeback/reversal flags, P&L/cash-flow feed into monthly report.
16. **Refunds & reversals** — Yoco/PayFast refund flows, manual reversal action, evidence bundle per invoice.
17. **Audit trail, accountant pack & certified export** — hash-chained `document_events`, document history PDF, trial balance + year-end ZIP.
18. **Trust & offboarding** — full export, read-only grace period, Archive plan, deletion + certificate, legal holds, disclosure log, Trust & Compliance page, operator agreement acceptance at sign-up.
19. **Digital POD + OCR** — on-screen signature, GPS, OCR quantity/signature checks.
20. **SARS e-invoicing readiness** — keep invoice data structured and exportable for SARS's planned e-invoicing / real-time VAT reporting (watch SARS announcements).

When starting work, read this file, then `docs/PRD.md` (create it in milestone 1 from section 1).

Related (non-code) documents:
- `docs/legal-compliance.md` — legal & compliance requirements (registrations, POPIA operator duties, PAIA, ToS clauses, offboarding, disputes, cross-border hosting).
- `business/business-portfolio.md` — company profile for clients and partners.
- `business/marketing-strategy.md` — go-to-market incl. Reddit (CRED) and AI-search visibility.
- `business/launch-checklist.md` — everything to do before taking paying clients.
- `business/private/` — personal documents, **git-ignored**; never commit.
