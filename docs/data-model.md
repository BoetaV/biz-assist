# Data model

Source of truth: `backend/app/models/` and the Alembic migrations in `backend/alembic/versions/`.
This page tracks what exists and what comes next.

## Conventions

- Primary keys are UUIDs (`uuid4`), except join tables, which use composite keys.
- Every business-scoped table has `business_id` (FK → `businesses.id`, `ON DELETE CASCADE`) and every query filters by it. The request's tenant comes from `get_current_business` (`app/core/deps.py`): the `X-Business-Id` header if sent, otherwise the user's first membership. The membership is always checked.
- Money is `NUMERIC(14,2)`, mapped to `Decimal` (see `Base.type_annotation_map`). Never floats.
- Timestamps are `timestamptz`. Displayed in `Africa/Johannesburg`.
- JSON columns are `JSONB` on Postgres.
- Constraint names follow the naming convention in `app/models/base.py`, so Alembic autogenerate stays stable.

## Milestone 1: in place

| Table | Columns | Notes |
|---|---|---|
| `users` | id, email (unique, lower-cased), name, phone, password_hash (nullable for Google sign-in), created_at, updated_at | Argon2 password hashes |
| `businesses` | id, name, trading_name, reg_no, vat_no, vat_registered, address, email, phone, logo_url, bank_details (JSONB), brand_color, invoice_prefix, quote_prefix, payment_terms_days, currency ('ZAR'), timestamps | `email` and `phone` added beyond CLAUDE.md §4: both are printed on tax invoices |
| `memberships` | user_id + business_id (PK), role (`owner`/`admin`/`staff`), timestamps | A user can belong to several businesses |
| `audit_log` | id, business_id, user_id, action, entity_type, entity_id, data (JSONB), created_at | Written in the same transaction as the change |

`bank_details` shape: `{bank_name, account_holder, account_number, branch_code, account_type}`.

Validation rules (backend `app/schemas/business.py`, mirrored in `frontend/lib/schemas.ts`):
- VAT number is required when `vat_registered`, and must be 10 digits starting with 4.
- Prefixes: 2–6 capital letters. Brand colour: `#RRGGBB`. Payment terms: 0–365 days.

## Milestone 2: in place

| Table | Columns | Notes |
|---|---|---|
| `customers` | id, business_id, name, contact_person, email (lower-cased), phone_whatsapp (E.164), address, vat_no, tags (JSONB array), notes, credit_limit (NUMERIC 14,2), whatsapp_opt_in, whatsapp_opt_in_at, timestamps | Index (business_id, name). Opt-in time is set/cleared by the service whenever consent changes, and audited. Delete is a hard delete (POPIA erasure); its audit entry keeps only the id. |
| `products` | id, business_id, name, description, unit ('each'), unit_price (NUMERIC 14,2, excl. VAT), vat_applicable, active, timestamps | Index (business_id, name). `active = false` is "archived": kept for old documents, hidden from pickers. |

Input normalisation (`app/services/parsing.py`, mirrored in `frontend/lib/format.ts`):
- Phones: SA local formats become E.164 (`082 123 4567` → `+27821234567`); other countries need `+`/`00`.
- Money: accepts `R 1 234,56`, `1,234.56`, `1234.5`; one comma followed by 1–2 digits is a decimal comma, otherwise commas are thousands separators. Rounded half-up to cents. Sent back as a `"1234.50"` string, never a float.

## Milestone 3: in place

| Table | Key columns | Notes |
|---|---|---|
| `quotes` | business_id, customer_id (RESTRICT), number (null while draft), status, issue_date, valid_until, subtotal, vat_total, total, notes, terms, sent_at, accepted_at, declined_at, converted_invoice_id | Unique (business_id, number) |
| `invoices` | business_id, customer_id (RESTRICT), number, status, issue_date, due_date, subtotal, vat_total, total, amount_paid, balance, source_quote_id, voided_at, void_reason | Unique (business_id, number); indexes on (business_id, status) and (business_id, due_date) |
| `document_lines` | business_id, quote_id *or* invoice_id, position, product_id (SET NULL), description, unit, qty NUMERIC(12,3), unit_price, discount_pct, vat_rate, line_total (excl. VAT) | CHECK exactly one parent. Two FKs rather than CLAUDE.md's `document_type/document_id` pair, so the database enforces integrity and cascades. `vat_rate` is a snapshot (15 or 0) |
| `payments` | business_id, invoice_id, customer_id, amount (> 0), method (eft/cash/card/payment_link/other), reference, paid_at, recorded_by | |
| `document_sequences` | (business_id, kind) PK, next_value | Row-locked when a document is issued |

**Statuses.** Stored: quote `draft/sent/accepted/declined/converted`, invoice `draft/sent/partially_paid/paid/void`. Derived on read (never stored, so no nightly job is needed): quote `expired` (sent and `valid_until` passed), invoice `overdue` (sent/partially paid and `due_date` passed). "Today" is the Johannesburg date.

**Numbering.** Drafts have no number. The number is assigned when a document is issued ("mark as sent"), from `document_sequences` under `SELECT … FOR UPDATE`, in the same transaction. Deleted drafts and failed issues never burn a number; concurrent issues queue on the lock. Proven by `tests/test_numbering_pg.py` against Postgres (25 concurrent issues, 5 rolled back → exactly 1…20).

**Totals** (`services/totals.py`, mirrored in `frontend/lib/totals.ts`): line net = round(qty × price × (1 − discount%), 2); VAT computed once per rate on that rate's subtotal (no per-line cent drift); half-up rounding.

**Immutability.** Only drafts can be edited or deleted. A sent invoice with no payments can be voided (owner/admin, reason required); it keeps its number. Customers with any quote or invoice can't be deleted (SARS record retention).

## Milestone 4: in place (plus credit notes)

| Table | Key columns | Notes |
|---|---|---|
| `credit_notes` | business_id, customer_id, invoice_id (RESTRICT), number (CN-000001, gap-free), issue_date, reason, subtotal, vat_total, total | Issued immediately; never edited or deleted. Lines live in `document_lines.credit_note_id` (CHECK: exactly one of quote/invoice/credit note) |
| `invoices` (+) | amount_credited | balance = total − amount_paid − amount_credited. New stored status `credited` (fully credited, nothing paid) |
| `businesses` (+) | credit_note_prefix ('CN') | |
| `reminder_rules` | business_id, days_offset (−30…120, unique per business), tone (friendly/firm/final), channel (whatsapp/email), active | Defaults on first use: −3 friendly, +7 firm, +30 final |
| `reminders` | business_id, invoice_id, customer_id, rule_id (null = by hand), channel, tone, status (due/sent/skipped), message, skip_reason, sent_at | Unique (invoice_id, rule_id): a rule fires at most once per invoice |

**Credit notes.** Allowed on sent / part-paid invoices, up to the balance still owed. Refunding money already received is not supported yet. An invoice with credit notes can't be voided.

**Ageing** (`services/debtors.py`, pure + tested): by days past the due date — Current (not yet due), 1–30, 31–60, 61–90, 90+. CLAUDE.md names these "Current / 30 / 60 / 90 / 120+"; the UI shows the explicit ranges so owners don't have to guess.

**Statement**: opening balance (everything before the start date) + invoices (debit), credit notes and payments (credit) with a running balance + ageing at the end date. Drafts and void invoices are excluded.

**Reminders**: the ARQ cron job `plan_reminders` runs at 06:00 UTC (08:00 SAST) and also runs, idempotently, whenever the reminders list is loaded. Each open invoice gets the *latest* rule it has reached (a 40-day-late invoice gets the final reminder, not all three), once. WhatsApp reminders need the customer's opt-in (POPIA); otherwise the reminder is stored as `skipped` with the reason and listed as "follow up another way". Messages are plain-text Jinja templates in `app/templates/messages/`. Without the WhatsApp Business API, sending is manual (WhatsApp opens with the message filled in); with it, reminders are sent through the API, and automatically if the business turns on `wa_auto_reminders` (milestone 7).

## Milestone 5: in place

| Table | Key columns | Notes |
|---|---|---|
| `monthly_reports` | business_id, period ('YYYY-MM', unique per business), metrics (JSONB), narrative, recommendations (JSONB, 3 × {title, detail}), narrative_source ('claude' \| 'rules'), model, generated_at, pdf_url (unused: PDFs are rendered on demand) | Regenerating a period updates the row |
| `ai_usage` | business_id, feature, model, input_tokens, output_tokens, request_id, created_at | Every Claude call, per business (CLAUDE.md §6) |

**Metrics** (`services/reports.py`, pure + tested): revenue = invoices excl. VAT − credit notes excl. VAT (by issue date); invoiced = the same incl. VAT; collected = payments by payment date; collection rate = collected ÷ invoiced; outstanding / overdue / ageing are rebuilt as at the period end from payments and credits up to that date; DSO = outstanding ÷ last 90 days' invoicing × 90; quote conversion = share of quotes *sent* in the period that were accepted or invoiced; avg days to accept = for quotes accepted in the period; active customers = invoiced in the period; top 5 customers (excl. VAT, net of credits) and products (invoice lines, grouped by product or description); 12-month trend; MoM and YoY over the same number of days, so month-to-date compares fairly.

**Narrative**: `integrations/claude.py` sends the metrics JSON only (never documents or contact details) to `claude-sonnet-5-5` with a JSON-schema output format (`summary` + `recommendations`), effort `medium`, and server-side refusal fallbacks (`fallbacks: "default"`). Prompts: `integrations/prompts/monthly_narrative.v1.{system,user}.j2`. Without `ANTHROPIC_API_KEY`, or if the call errors, is declined, is cut off or doesn't validate, a rule-based narrative from the same metrics is stored instead (`narrative_source = 'rules'`).

**Schedule**: ARQ cron `monthly_reports` on the 1st at 05:00 UTC (07:00 SAST) creates last month's report for every business that has issued an invoice. Then each owner gets it on WhatsApp (template `monthly_report`, PDF attached) if `wa_monthly_report` is on; email delivery is still to come.

## Milestone 6: in place

| Table | Key columns | Notes |
|---|---|---|
| `delivery_notes` | business_id, invoice_id, customer_id, number (DN-000001), status (issued \| out_for_delivery \| delivered \| partially_delivered \| disputed \| cancelled), deliver_to, delivered_at, gps_lat/lng, signed_by_name, captured_by (screen \| photo \| office), needs_check, customer_confirmed_at, exception_reason | No draft state: numbered when made, cancelled if not needed. The QR token is derived (id + HMAC), not stored |
| `delivery_note_lines` | delivery_note_id, document_line_id, qty_ordered, qty_delivered, qty_credited | `qty_credited`: shortfall settled by a credit note |
| `delivery_files` | business_id, delivery_note_id, kind (signature \| photo), data (bytea), sha256, wa_message_id (unique) | In the database, not public storage: evidence and personal information |
| `refunds` | business_id, payment_id, invoice_id, customer_id, kind (refund \| chargeback \| bank_reversal), outcome (credit \| reopen), status (pending \| succeeded \| failed), amount, reason, provider, provider_refund_id, effective_on, credit_note_id | Covers both `refunds` and `payment_reversals` from CLAUDE.md §4: they affect an invoice the same way. A reopened invoice goes back to sent/partially_paid (no separate status) |
| `ai_documents` | business_id, customer_id (SET NULL), kind (proposal \| cover_letter \| payment_reminder \| follow_up \| quotation_response \| price_increase \| letter), status (draft \| final \| template), title, prompt_inputs (JSON: the request, for regeneration and audit), content_md, model (null for hand-made copies), created_by, created_at, updated_at | Templates are rows with `status = 'template'`; "Use" copies one into a new draft, "style of" passes its text as a style example |

**Writer** (`services/ai_writer.py`): the prompt is built from the business profile plus, when picked, the customer (name, contact, address, VAT no; never email or phone), a quote or invoice (lines, totals, balance, days overdue) and a template, all loaded through tenant scope. Prompts: `integrations/prompts/writer.v1.{system,user}.j2`. The model is told to use only given facts and to leave `[placeholders]` for anything missing. Payment reminders use `claude-haiku-5-5` (effort `low`); everything else uses `claude-sonnet-5-5` (effort `medium`, server-side refusal fallbacks). Output streams to the browser as Server-Sent Events and is saved as a **draft** when complete; a stopped stream saves nothing. Every call, including declined or empty ones, is logged to `ai_usage`.

**Quote from text**: `integrations/prompts/quote_from_text.v1.*` gets the free text plus the catalogue (product ids, names and units, **no prices**). The model returns JSON (schema-validated): lines with an optional `product_id`, qty and unit, plus assumptions. Prices are filled in server-side from the business's own products only; unknown or other businesses' ids are dropped to unpriced free-text lines, and the owner fills those in.

**Export**: markdown → HTML (markdown-it, raw HTML disabled) in `templates/pdf/letter.html` (letterhead) → PDF via WeasyPrint; Word via python-docx (`services/ai_export.py`).

## Milestone 7: in place

| Table / column | Key columns | Notes |
|---|---|---|
| `whatsapp_messages` | business_id, customer_id (CASCADE: deleted with the customer), direction (inbound \| outbound), kind (text \| document \| template \| media), status (queued \| sent \| delivered \| read \| failed \| received), phone (E.164), body, template_name, params (JSON: template parameters, share token, reminder/payment id, statement period), doc_type (invoice \| quote \| statement \| reminder \| receipt \| report), doc_id, doc_label, media_id / media_type / media_mime / media_filename (inbound), wa_message_id (unique), error, sent_at, delivered_at, read_at, seen_at (owner opened the chat), created_by | `customer_id` is null for messages to the owner (monthly report). `created_at` is set in Python (microseconds) so threads keep their order |
| `businesses.wa_auto_reminders` | bool, default false | Send rule-based reminders automatically each morning |
| `businesses.wa_monthly_report` | bool, default true | WhatsApp the monthly report to the owner |

**Rules** (`services/whatsapp.py`):
- Starting a conversation needs an approved template, and only goes to customers with `whatsapp_opt_in` (POPIA). Refused before anything is numbered: a draft stays a draft.
- Within 24 hours of the customer's last message (the customer-service window), replies are free text and documents go as a PDF with a caption: no template, no opt-in needed.
- Inbound `STOP` / `START` (also UNSUBSCRIBE, OPT OUT / SUBSCRIBE, OPT IN) switch the customer's opt-in, audited with source `whatsapp_keyword`.
- Status only moves forward (webhooks can arrive out of order). A failed reminder goes back to `due`.
- Inbound routing with one shared platform number: the most recent conversation with that phone wins, else a customer record with that number; unknown numbers are not stored.

**Sending**: the API stores a `queued` row and enqueues `send_whatsapp` on ARQ (job id `wa:<id>`, up to 4 tries, 30/60/90 s back-off on throttling and outages). If Redis isn't reachable it sends in-process instead. The worker renders the PDF, uploads it to WhatsApp (`/media`), then sends the template or document. Templates, their exact text and parameter order are in `TEMPLATES` (also shown on the WhatsApp page until the API is connected): `invoice_sent`, `quote_sent`, `payment_reminder`, `payment_received`, `statement_sent`, `monthly_report`.

**Share links** (`services/share_links.py`): `/d/<token>` opens a read-only view of one sent invoice, quote or current statement. The token is `kind letter + base64url(uuid) + 12-byte HMAC-SHA256 (JWT_SECRET)`, 39 characters, nothing stored. Drafts are never shown. Template URL buttons use the token as their dynamic suffix.

## Milestone 8: in place

| Table / column | Key columns | Notes |
|---|---|---|
| `payment_accounts` | business_id, provider (yoco \| payfast, unique per business), credentials (Fernet-encrypted JSON: Yoco secret key + webhook secret; PayFast merchant id/key/passphrase/sandbox), mode (live \| test), label (safe to show), webhook_id (Yoco subscription) | The business's *own* merchant account: money goes straight to them |
| `payment_links` | business_id, invoice_id, provider, amount, status (open \| paid \| superseded \| attention), mode, provider_ref (Yoco checkout id; for PayFast our own id = `m_payment_id`; unique per provider), url (Yoco hosted page), payment_id, amount_received, note, paid_at | One open link per invoice balance; a new balance supersedes it |
| `payments.provider`, `payments.provider_ref` | provider_ref unique (`yoco:<payment id>`, `payfast:<pf_payment_id>`) | A webhook delivered twice never records a payment twice |
| `businesses.payment_provider` | yoco \| payfast \| null | Which connected provider "Pay now" uses |

**Flow**: the invoice PDF/HTML shows "Pay online" with the share link (`/d/<token>`) when the invoice is open and an account is connected; the WhatsApp `invoice_sent` / `payment_reminder` button is "View and pay". "Pay now" on that page asks the API for a payment link for the current balance (reused if unchanged): Yoco returns a hosted checkout URL (redirect); PayFast returns a signed form the browser posts. Return URLs only show a thank-you page: money is recorded from provider notifications alone.

**Reconciliation** (`services/payments.py`):
- Yoco: `POST /webhooks/yoco/{business_id}`, Standard Webhooks signature (HMAC-SHA256 over `id.timestamp.body`, key = base64 after `whsec_`, 3-minute tolerance) with that business's webhook secret; `payment.succeeded` only; matched by `payload.metadata.checkoutId`; ignored if `payload.mode` differs from the account mode (test can't settle live).
- PayFast: `POST /webhooks/payfast/{business_id}` (ITN). Signature (MD5 of the fields as received, up to `signature`, PHP-urlencoded, + passphrase), merchant id, `payment_status = COMPLETE`, `amount_gross` equals the link amount, then server confirmation `POST /eng/query/validate` must answer `VALID`.
- Recording: row-locks the invoice, records `min(paid, balance)` as a `payment_link` payment (recorded_by null), settles the invoice, sends a WhatsApp `payment_received` receipt when possible. Overpayments, or payments on an invoice already paid/void, set the link to `attention` with a note for the owner (dashboard alert, invoice card, "Mark as dealt with").

**Secrets**: provider keys are encrypted with `SECRETS_KEY` (Fernet). Without it, development derives a key from `JWT_SECRET`; production refuses to store credentials. Disconnecting deletes the Yoco webhook and closes open links.

## Next milestones

- **Backlog** recurring invoices; refunds/credit notes on fully paid invoices; customer credit balances.
