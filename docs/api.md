# API (v1)

Base path `/api/v1`. Interactive docs at `http://localhost:8000/docs` in development.

The browser never calls the API origin directly: Next.js proxies `/api/v1/*` and `/media/*` (see `frontend/next.config.ts`), so auth cookies stay first-party.

## Auth

Cookies set on login/register/refresh:

| Cookie | Path | httpOnly | Lifetime | Purpose |
|---|---|---|---|---|
| `ba_access` | `/` | yes | 15 min | Access JWT |
| `ba_refresh` | `/api/v1/auth` | yes | 30 days | Refresh JWT, sent only to auth endpoints |
| `ba_session` | `/` | no | 30 days | Non-secret hint: frontend middleware uses it to choose app vs login screen. Grants nothing. |

`Authorization: Bearer <access>` is also accepted (for scripts and tests).

| Method | Path | Body | Result |
|---|---|---|---|
| POST | `/auth/register` | `{email, password (8–128), name}` | 201 user + cookies · 409 email taken |
| POST | `/auth/login` | `{email, password}` | 200 user + cookies · 401 |
| POST | `/auth/refresh` | (refresh cookie) | 204 new cookies · 401 and cookies cleared |
| POST | `/auth/logout` | | 204, cookies cleared |
| GET | `/auth/me` | | `{user, businesses: [{id, name, logo_url, role}]}` |

## Business (tenant)

Send `X-Business-Id: <uuid>` to pick a business. Without it, the user's first business is used.

| Method | Path | Who | Result |
|---|---|---|---|
| POST | `/businesses` | any signed-in user | 201, the caller becomes `owner` |
| GET | `/businesses` | signed in | businesses the user belongs to |
| GET | `/business` | member | current business · 409 `onboarding_required` if the user has none · 403 if `X-Business-Id` isn't theirs |
| PATCH | `/business` | owner, admin | partial update. Explicit `null` clears optional fields and is ignored for required ones |
| POST | `/business/logo` | owner, admin | multipart `file`. PNG/JPG/WebP by file signature (SVG rejected), ≤ 2 MB → 413/415 |

## Customers

All members can list/create/edit. Delete and POPIA export: owner/admin. Other businesses' ids return 404.

| Method | Path | Notes |
|---|---|---|
| GET | `/customers?q=&tag=&sort=name\|-name\|created_at\|-created_at&limit=50&offset=0` | `{items, total, limit, offset}`. `q` matches name, contact, email, and phone digits (`082 123` finds `+27821234567`) |
| GET | `/customers/tags` | Distinct tags, A–Z |
| POST | `/customers` | Blank strings become null; phone normalised; tags de-duplicated case-insensitively |
| GET / PATCH / DELETE | `/customers/{id}` | PATCH: explicit `null` on `name` is ignored; `tags: null` clears tags. Changing `whatsapp_opt_in` stamps/clears `whatsapp_opt_in_at` |
| GET | `/customers/{id}/export` | POPIA access request: everything held about the customer, as JSON |
| POST | `/customers/import?dry_run=true` | multipart `file` (CSV) → `ImportResult` (below) |

## Products

| Method | Path | Notes |
|---|---|---|
| GET | `/products?q=&status=active\|archived\|all&sort=name\|-name\|unit_price\|-unit_price\|-created_at` | Paginated like customers. Default `status=active` |
| POST | `/products` | `unit_price` required, ≥ 0, excl. VAT. Blank `unit` → `each` |
| GET / PATCH / DELETE | `/products/{id}` | Archive with `PATCH {active: false}`. Delete: owner/admin |
| POST | `/products/import?dry_run=true` | Requires Name and Price columns |

## CSV import

Send the same file twice: first with `dry_run=true` to preview, then `dry_run=false` to save. Nothing is written on a dry run.

- Accepts UTF-8 (with or without BOM) and Windows-1252; comma, semicolon or tab delimited. Max 2 MB / 5 000 rows.
- Headers are matched loosely ("Customer Name", "Cell", "E-mail", "Price excl VAT"…); unknown columns are listed in `unmapped_columns` and ignored.
- Duplicates are skipped: customers by email (or by name when there's no email), products by name; both against existing records and within the file.
- Imported customers are never opted in to WhatsApp.

```json
{"dry_run": true, "total_rows": 6, "valid": 4, "created": 0, "duplicates": 0,
 "errors": [{"row": 6, "field": "phone_whatsapp", "message": "Use a 10-digit SA number…"}],
 "unmapped_columns": ["Shoe size"], "preview": [{"name": "…"}]}
```

File-level problems (no Name column, empty, too large, unreadable) return 422 with a message.

## Quotes & invoices

Money in responses is a decimal string; `qty`/percentages are plain decimals (`"2.5"`, `"15"`). Inputs accept `"R 4 500,00"`-style amounts.

| Method | Path | Notes |
|---|---|---|
| GET | `/quotes?q=&status=draft\|sent\|open\|accepted\|declined\|expired\|converted&customer_id=` | List items: number, status, customer_name, dates, total |
| POST | `/quotes` | `{customer_id, issue_date?, valid_until?, lines: [{product_id?, description, unit?, qty, unit_price, discount_pct?, vat_applicable?}], notes?, terms?}` → draft |
| GET / PUT / DELETE | `/quotes/{id}` | PUT replaces the draft (incl. lines). PUT/DELETE: drafts only (409) |
| POST | `/quotes/{id}/send` · `/accept` · `/decline` · `/convert` · `/duplicate` | `send` assigns the number. `convert` (sent/accepted) returns a **draft invoice** (201) |
| GET | `/invoices?q=&status=draft\|unpaid\|overdue\|partially_paid\|paid\|void&customer_id=&sort=` | `days_overdue` included |
| GET | `/invoices/summary?customer_id=` | outstanding, overdue, unpaid/overdue/draft counts, paid in last 30 days |
| POST | `/invoices` | Like quotes, with `due_date?` (default: issue date + business payment terms) |
| GET / PUT / DELETE | `/invoices/{id}` | Drafts only for PUT/DELETE. Deleting a converted draft puts its quote back to "accepted" |
| POST | `/invoices/{id}/send` | Assigns the number. 422 if VAT-registered and total > R5 000 without a customer address (SARS full tax invoice) |
| POST | `/invoices/{id}/payments` | `{amount, method, reference?, paid_at?}`. 409 on drafts/void; 422 if more than the balance or dated in the future. Row-locked |
| DELETE | `/invoices/{id}/payments/{payment_id}` | owner/admin; recalculates balance and status |
| POST | `/invoices/{id}/void` | owner/admin; `{reason}`; only with no payments |
| POST | `/invoices/{id}/duplicate` | New draft with today's dates |
| POST | `/quotes/preview`, `/invoices/preview` | Unsaved editor content → HTML, exactly as the PDF will look. Saves nothing |
| GET | `/{quotes\|invoices}/{id}/html` · `/pdf?download=true\|false` | Same template; PDF via WeasyPrint. HTML is served with a no-script CSP |

PDF resources: the WeasyPrint fetcher only loads the business logo from local media or the R2 public bucket; any other URL (file paths, internal hosts) is refused.

## Credit notes

| Method | Path | Notes |
|---|---|---|
| POST | `/invoices/{id}/credit-notes` | owner/admin. `{reason, lines: [...]}` → 201 credit note. 409 if not sent/part paid; 422 if total > balance |
| GET | `/credit-notes?customer_id=` · `/credit-notes/{id}` · `/html` · `/pdf` | |

## Debtors

| Method | Path | Notes |
|---|---|---|
| GET | `/debtors/ageing?as_of=` | `{as_of, totals: {current, d30, d60, d90, d120, total, overdue}, customers: [...]}`, most overdue first |
| GET | `/customers/{id}/statement?start=&end=` | Default: start of the month two months ago → today. Also `/statement/html` and `/statement/pdf` |
| GET | `/reminders?status=due\|sent\|skipped` | Plans today's reminders first (idempotent) |
| POST | `/reminders/{id}/sent` · `/skip` · `/reopen` | |
| POST | `/invoices/{id}/remind` | A reminder now, tone by lateness. 409 unless sent and unpaid |
| GET / PUT | `/reminder-rules` | PUT (owner/admin) replaces the list: `{rules: [{days_offset, tone, channel, active}]}`; same-day duplicates → 422 |

## Dashboard & reports

| Method | Path | Notes |
|---|---|---|
| GET | `/reports/dashboard` | `{metrics, has_activity, ai_enabled}` for this month so far |
| GET | `/reports/monthly` | Stored reports, newest first |
| POST | `/reports/monthly/{YYYY-MM}/generate` | owner/admin. Creates or refreshes; the current month is month-to-date. 422 for future months |
| GET | `/reports/monthly/{YYYY-MM}` · `/html` · `/pdf` | 404 if not generated yet |

## AI Writer

All return 503 when `ANTHROPIC_API_KEY` isn't set (except `/ai/status` and plain document CRUD). Output is always a draft for the owner to review.

| Method | Path | Notes |
|---|---|---|
| GET | `/ai/status` | `{enabled, model, fast_model}` |
| POST | `/ai/generate` | Body `{kind, customer_id?, quote_id?, invoice_id?, template_id?, brief, tone, language: en\|af\|zu\|xh, length, channel, title?}`. `payment_reminder` needs `invoice_id`. Response `text/event-stream`: `event: delta` `{text}` …, then `event: done` `{id, truncated}` (saved draft) or `event: error` `{message}` |
| GET | `/ai/documents?status=&q=` | Newest first; templates only with `status=template` |
| GET / PATCH / DELETE | `/ai/documents/{id}` | PATCH `{title?, content_md?, status?: draft \| final, customer_id?}` |
| POST | `/ai/documents/{id}/template` | Saves a copy as a template |
| POST | `/ai/templates/{id}/use` | New draft from a template |
| POST | `/ai/render` | `{title, content_md, customer_id?}` → letterhead HTML for the live preview |
| GET | `/ai/documents/{id}/pdf` · `/docx` | Downloads |
| POST | `/ai/quote-from-text` | `{text}` → `{lines: [{product_id, description, qty, unit, unit_price, vat_applicable}], assumptions}`; `unit_price` only from saved products, otherwise null |

## WhatsApp

Sending returns the message as `queued`; poll `GET /whatsapp/messages/{id}` (or the thread) for `sent` / `delivered` / `read` / `failed` + `error`. All sends return 503 until `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID` are set, 422 without a customer WhatsApp number, 409 when POPIA consent is missing outside the 24-hour window.

| Method | Path | Notes |
|---|---|---|
| GET | `/whatsapp/status` | `{enabled, display_number, templates: [{name, category, body, header_document, button}], unread}` |
| GET | `/whatsapp/conversations?q=` | One row per customer: `{customer_id, name, phone, opt_in, last, unread, window_open_until}`, newest first |
| GET | `/whatsapp/conversations/{customer_id}` | Thread: `{..., window_open_until, messages: [...]}` (last 100, oldest first) |
| POST | `/whatsapp/conversations/{customer_id}/seen` | Marks inbound messages as seen (204) |
| POST | `/whatsapp/conversations/{customer_id}/messages` | `{body}` free-text reply; 409 outside the 24-hour window |
| POST | `/whatsapp/send` | `{kind: invoice\|quote\|statement\|reminder\|receipt, id, start?, end?}`. `id` is the invoice, quote, customer (statement), reminder or payment. A draft invoice/quote is numbered first |
| GET | `/whatsapp/messages?doc_type=invoice\|quote\|statement&doc_id=` | What was sent for a document (an invoice includes its reminders and receipts) |
| GET | `/whatsapp/messages/{id}` · `/media` | One message; `/media` streams an inbound photo/file (inline only for JPEG/PNG/WebP/PDF, `CSP: sandbox`) |
| GET | `/whatsapp/share/{invoice\|quote\|statement}/{id}` | `{url}`: the customer link (for click-to-chat without the API). 409 for drafts |

### Webhooks (no session)

| Method | Path | Notes |
|---|---|---|
| GET | `/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=&hub.challenge=` | Returns the challenge when the token matches `WHATSAPP_VERIFY_TOKEN`, else 403 |
| POST | `/webhooks/whatsapp` | Checks `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with `WHATSAPP_APP_SECRET`) before parsing; 401 if wrong or missing. Stores inbound messages (once per `wa_message_id`) and status updates for our phone number id only. Returns `{messages, unrouted, statuses}` |

### Public document links (no session)

| Method | Path | Notes |
|---|---|---|
| GET | `/public/documents/{token}` | `{kind, business_name, logo_url, brand_color, title, number, customer_name, status, issue_date, due_date, total, balance}`; 404 for invalid tokens and drafts |
| GET | `/public/documents/{token}/html` · `/pdf` | Same rendering as the owner sees; `X-Robots-Tag: noindex` |

**STOP / START (POPIA).** An inbound STOP (or UNSUBSCRIBE, OPT OUT) sets the customer's `whatsapp_opted_out_at`: every send to them then returns 409, even inside the 24-hour window, until they reply START (or SUBSCRIBE, OPT IN), or an owner/admin records renewed agreement with `PATCH /customers/{id}` `{whatsapp_opt_in: true}` (audited as `overrides_stop`). Each change of consent gets one plain-text confirmation reply, which isn't charged to the plan.

## Online payments

| Method | Path | Notes |
|---|---|---|
| GET | `/payments/settings` | `{accounts: [{provider, mode, label, created_at}], preferred, yoco_webhook_url, payfast_notify_url}` |
| POST | `/payments/yoco` | owner/admin. `{secret_key}`: registers our webhook with Yoco (validates the key). 422 if Yoco refuses it |
| POST | `/payments/payfast` | owner/admin. `{merchant_id, merchant_key, passphrase?, sandbox}` |
| DELETE | `/payments/{yoco\|payfast}` | owner/admin. Disconnects; open links are closed |
| PUT | `/payments/preferred` | owner/admin. `{provider}`: which one Pay now uses |
| GET | `/invoices/{id}/payment-links` | Newest first |
| GET | `/payments/attention` | Links whose payment needs the owner (overpaid, invoice already closed) |
| POST | `/payments/links/{id}/resolve` | owner/admin. Marks an attention link as dealt with |
| POST | `/public/documents/{token}/pay` | No session. `{provider, method: GET\|POST, url, fields}`: redirect (Yoco) or auto-submitted form (PayFast). 409 when nothing is owed or no provider is connected |
| POST | `/webhooks/yoco/{business_id}` | Signed by Yoco (`webhook-id`, `webhook-timestamp`, `webhook-signature`); 401 if wrong |
| POST | `/webhooks/payfast/{business_id}` | PayFast ITN (form-encoded). 401 bad signature / not confirmed by PayFast, 400 amount mismatch, `OK` otherwise |

`GET /public/documents/{token}` also returns `can_pay` and `pay_provider`. Payments in invoice responses carry `provider` when they were made online.

## Plans & billing

Plans live in `backend/app/services/plans.py`. A new business gets a 14-day Pro trial, then Free unless it subscribes.

| Method | Path | Notes |
|---|---|---|
| GET | `/plans` | No session. The price list |
| GET | `/billing` | `{plan, state: trial\|active\|cancelled\|past_due\|free, paid_plan, renews_at, trial_ends_at, usage_resets_at, usage: [{quota, label, used, limit}], plans, billing_enabled}` |
| POST | `/billing/checkout` | owner. `{plan: starter\|pro}` → `{action, fields}`: a signed PayFast subscription form to auto-submit. 503 when no platform merchant is configured |
| POST | `/billing/cancel` | owner. Stops renewing; the plan runs to `renews_at` |
| POST | `/webhooks/payfast-billing` | PayFast ITN for plan charges and cancellations. Idempotent per `pf_payment_id` |

Limits are enforced when quotes/invoices are issued (`/send`), on AI generation, on WhatsApp Cloud sends, and when switching on automatic reminders. A refused action returns **402** `{"detail": "...", "code": "plan_limit", "quota": "documents|ai|whatsapp|auto_reminders"}`; the frontend adds a "See plans" link. `GET /whatsapp/status` returns `can_send: false` on plans without WhatsApp sending, and the app falls back to click-to-chat links.

## Team (milestone 10)

| Method | Path | Notes |
|---|---|---|
| GET | `/team` | `{members: [{user_id, name, email, role, joined_at, is_you}], invites, seats, seats_used}` |
| POST | `/team/invites` | `{email, role: admin\|staff\|accountant}` → invite with a one-time `url` (only shown now). Owner invites any role; admin invites staff and accountants. 402 `quota: "seats"` when the plan is full (pending invites hold a seat; accountants are free) |
| POST | `/team/invites/{id}/link` | A fresh link and 7 more days; the old link stops working |
| DELETE | `/team/invites/{id}` | Cancel |
| PATCH | `/team/members/{user_id}` | owner. `{role}` (never to or from owner) |
| DELETE | `/team/members/{user_id}` | Owner removes anyone but themselves; admin removes staff and accountants. Access ends at once |
| GET | `/invites/{token}` | No session. `{business_name, invited_by, email, role, state: valid\|expired\|used\|revoked}` |
| POST | `/invites/{token}/accept` | Signed in **with the invited email** → `{business_id}`. 403 other email, 410 expired/used/cancelled |

**Accountant role:** only `GET` requests (403 "Accountants have read-only access" otherwise), and no `/whatsapp/*` at all.

## Bank statements (milestone 11)

Starter and Pro (402 `quota: "bank_import"` on Free).

| Method | Path | Notes |
|---|---|---|
| POST | `/bank/imports` | multipart `file`: CSV (header row found by name, anywhere in the first 30 lines; one signed amount column or credit/debit columns) or OFX, ≤ 2 MB → `{added, duplicates, debits_skipped, rows_skipped}`. Only deposits are kept; re-imports skip what's already there |
| GET | `/bank/imports` | Last 20 |
| GET | `/bank/transactions?status=review\|matched\|ignored` | `{items, counts}`. Review items carry a fresh `suggestion` `{invoice_id, number, customer_name, balance, confidence: high\|medium, reasons}` |
| POST | `/bank/transactions/{id}/match` | `{invoice_id}`: records an EFT payment dated the day it reached the bank |
| POST | `/bank/transactions/match` | `{items: [[transaction_id, invoice_id], ...]}` → `{matched, failed: [{transaction_id, error}]}` |
| POST | `/bank/transactions/{id}/unmatch` | Deletes the payment it recorded; back to review |
| POST | `/bank/transactions/{id}/ignore` · `/restore` | |

## Accounting (milestone 12)

Owner, admin and accountant. Periods up to a year.

| Method | Path | Notes |
|---|---|---|
| GET | `/accounting/vat?start=&end=` | Output VAT on the invoice basis: `{supplies, credits: [{rate, net, vat, gross}], standard_rated_net, zero_rated_net, output_vat, invoice_count, credit_note_count, vat_registered}`. Drafts and void invoices excluded |
| GET | `/accounting/export/{invoices\|invoice-lines\|credit-notes\|payments\|customers}?start=&end=` | CSV (UTF-8 with BOM for Excel). Text cells that start like a formula are prefixed with `'` |

## Deliveries & orders (milestones 13-14)

| Method | Path | Notes |
|---|---|---|
| POST | `/invoices/{id}/delivery-notes` | `{lines: [{document_line_id, qty}]?, deliver_to?, instructions?}`. Without `lines`: everything left. Never more than is left |
| GET | `/delivery-notes?status=all\|waiting\|delivered\|attention&q=` · `/delivery-notes/{id}` · `/{id}/pdf` · `/{id}/files/{file_id}` | Files are private, `no-store` |
| POST | `/delivery-notes/{id}/dispatch` · `/cancel` · `/record` · `/resolve` · `/send` | `record`: office entry, or confirming quantities on a photo. `send`: WhatsApp template `delivery_note_sent` |
| GET | `/invoices/{id}/order` | `{state: not_tracked\|open\|needs_attention\|closed, delivery, settled, notes, remaining, shortfall, credit_total}` |
| POST | `/invoices/{id}/order/credit-shortfall` | owner/admin. Issues the drafted credit note for goods not delivered. 409 on a paid invoice (needs a refund) |
| GET | `/attention` | Everything a person must decide |
| GET | `/public/deliveries/{token}` | No session. Goods only: no prices or phone numbers; address hidden once delivered |
| POST | `/public/deliveries/{token}/sign` | multipart: `data` (JSON), `signature`, `photos` (up to 4). Works once |

**Photos on WhatsApp:** any inbound image is checked for a delivery-note QR code by the worker. A valid code attaches it (even from an unknown number), marks the note delivered and sets `needs_check`. **Templates to submit to Meta:** `delivery_note_sent` (document header, 4 variables) and `delivery_confirmation` (4 variables, quick replies "Received" and "Problem").

## Refunds & reversals (milestone 16)

Owner and admin (listing: everyone). An invoice only changes once the money has moved.

| Method | Path | Notes |
|---|---|---|
| GET | `/invoices/{id}/refunds` | `{refunds, payments: [{payment_id, refundable, automatic}]}`. `automatic`: Yoco can send it back |
| POST | `/invoices/{id}/refunds` | `{payment_id, kind, outcome: credit\|reopen, amount, reason, through_provider?, for_shortfall?, effective_on?}`. `credit` issues a credit note for exactly that amount; `reopen` makes it owed again. Chargebacks and bank reversals always reopen |
| POST | `/refunds/{id}/retry` · `/refunds/{id}/settle` `{done}` | A pending Yoco refund: ask again (same idempotency key), or enter what the Yoco app shows |
| GET | `/invoices/{id}/evidence` | ZIP: timeline and WhatsApp conversation, invoice, quote, delivery notes, signatures and photos |
| GET | `/auth/signups` | No session. `{open}`. When closed, `/auth/register` returns 403 except for invited addresses |

Yoco sends `refund.succeeded` / `refund.failed` to the same webhook. Accounts connected before this release only subscribed to payments: disconnect and reconnect Yoco once. PayFast refunds are made in the PayFast dashboard and recorded here. Template to submit to Meta: `refund_processed` (4 variables).

## Errors

FastAPI's standard shape: `{"detail": "message"}`, or for 422 validation errors `{"detail": [{loc, msg, type}]}`. `ApiError.userMessage` in `frontend/lib/api.ts` turns both into one readable line.
