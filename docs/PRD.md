# Biz-Assist — Product Requirements (MVP)

## 1. Problem

South African small-business owners (trades, agencies, consultants, small suppliers) run their back office from WhatsApp, Excel and a free invoice app. They lose money in three places:

1. **Slow quoting**: quotes are retyped by hand, sent late, and not followed up.
2. **Late payment**: nobody chases overdue invoices consistently, and the owner can't see who owes what and for how long.
3. **No picture of the business**: there's no monthly view of revenue, collections and who the best customers are.

Most of these owners work from an Android phone, and their customers expect to receive documents on WhatsApp.

## 2. Target users

| Persona | Description | Primary device |
|---|---|---|
| **Owner-operator** (primary) | 1–10 staff, VAT-registered or not, issues 10–200 invoices per month | Android phone, sometimes a laptop |
| **Admin / bookkeeper** | Part-time staff who captures invoices and payments | Laptop |
| **Customer** (recipient) | Receives quotes, invoices and reminders on WhatsApp or email, pays by EFT or payment link | Phone |

## 3. Goals and success metrics

| Goal | Metric | MVP target |
|---|---|---|
| Faster quoting | Median time from "new quote" to "sent" | < 3 minutes |
| Faster collection | DSO of active businesses after 90 days | −20% against their first month |
| Habit | Weekly active owners / signed-up owners | ≥ 40% |
| WhatsApp adoption | Share of documents sent on WhatsApp | ≥ 50% |

## 4. Scope (MVP modules)

### 4.1 Quotes & Invoices
- Create quotes from line items or saved products; one-click convert quote → invoice.
- Recurring invoices; credit notes; PDF export; branded templates (logo, brand colour).
- VAT (15%) on/off per business, applied only if the business is VAT-registered.
- Valid SA tax invoice fields (see CLAUDE.md §5).
- Payment link (Yoco / PayFast) on the invoice.
- Gap-free sequential numbering per business (`INV-000123`, `QUO-000045`).
- Sent/paid invoices are immutable; corrections go through credit notes.

### 4.2 AI Writer
- Generate proposals, cover letters, payment reminders, follow-ups, quotation (RFQ) responses and price-increase notices.
- Uses the business profile, customer and invoice context.
- The user always reviews before sending. Edit, save as template, export PDF/DOCX.
- Quote-from-text: free text → suggested line items.

### 4.3 Customers & Debtors
- Customer CRM: contacts, notes, tags, WhatsApp opt-in (POPIA).
- Statement of account; age analysis (Current / 30 / 60 / 90 / 120+ days from due date).
- Record payments (EFT, cash, card, link); automated reminder rules.

### 4.4 Monthly Business Report
- Dashboard and PDF on the 1st of each month: revenue, collections, outstanding, overdue, collection rate, DSO, quote conversion, top customers and products, ageing, 12-month trend, MoM and YoY.
- AI-written narrative (150 words) with 3 recommendations, computed from metrics only.
- Delivered on WhatsApp and email.

### 4.5 WhatsApp
- Send quotes, invoices, statements and reminders as document messages with a "Pay now" link.
- Two-way inbox per customer with quick actions.
- Approved templates outside the 24-hour window; delivery and read status.

### Out of scope (backlog)
Stock/inventory, payroll, bank feed import, multi-currency, POS, accountant portal, native mobile app (PWA first).

## 5. Key user journeys

1. **Sign up → onboarding → first invoice in under 5 minutes**: register, then business profile (name, address, VAT, bank details, logo), then add a customer inline, then create an invoice, then send it on WhatsApp.
2. **Quote to cash**: quote from text, customer accepts, convert to invoice, automatic reminders, payment link paid, invoice reconciled automatically.
3. **Monday morning**: open the dashboard, see overdue customers, send reminders from the ageing list in two taps.
4. **Month end**: receive the monthly report on WhatsApp, open the PDF, act on the 3 recommendations.

## 6. Non-functional requirements

- **Mobile-first**: every core flow works one-handed at 360 px width; installable PWA.
- **Accessibility**: WCAG 2.2 AA; status is never shown by colour alone.
- **Multi-tenant**: every business table is scoped by `business_id`; users can belong to several businesses (owner / admin / staff).
- **Money**: `NUMERIC(14,2)` and `Decimal` only; ZAR formatting `R 12 345,67`.
- **Time**: `Africa/Johannesburg`; dates shown as `24 Nov 2026`.
- **Privacy (POPIA)**: WhatsApp opt-in per customer, no marketing without opt-in, data export and delete per customer, audit log.
- **Security**: httpOnly JWT cookies, tenant checks on every endpoint, secrets only in the environment, webhook signatures verified.

## 7. Pricing (launch)

| Plan | Who | Indicative limits |
|---|---|---|
| Free | Trying it out | 5 invoices/month, 1 user, Biz-Assist branding on PDFs |
| Starter | Owner-operator | Unlimited invoices, WhatsApp sending, reminders, 1 user |
| Pro | Growing team | Up to 5 users, AI Writer, monthly AI report, payment links |

## 8. Milestones

See CLAUDE.md §12. Milestone 1 (Foundation) delivers the repo scaffold, local docker-compose, auth, business onboarding, the app shell and design tokens.
