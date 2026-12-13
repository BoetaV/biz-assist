# Biz-Assist — Legal & Compliance Requirements

Version 1.0 · 13 Dec 2026 · Owner: Founder / Information Officer
Status: **working requirements, not legal advice.** Have a South African attorney (POPIA/tech law) and a registered accountant review before taking paying clients.

---

## 1. Our legal position in one paragraph

Biz-Assist is a **software service (SaaS)**. For our clients' customer and financial data, **the client is the "responsible party"** and **Biz-Assist is the "operator"** under POPIA. For our *own* customers (the businesses that subscribe), Biz-Assist is itself a responsible party. We are **never a party** to the contracts between our clients and their customers, and we never decide disputes between them.

---

## 2. Registrations (Biz-Assist as a business)

| # | Registration | Requirement | Show on Trust page |
|---|---|---|---|
| 2.1 | **CIPC — (Pty) Ltd** | Trade through a company, not personally. Declare **beneficial owners** to CIPC | Reg. number |
| 2.2 | **SARS income tax** | Company is registered for income tax on incorporation; obtain a Tax Compliance Status (TCS) PIN | TCS PIN |
| 2.3 | **VAT** | Compulsory once taxable supplies exceed **R2.3 million** in 12 months (from 1 Apr 2026). Voluntary from R120 000 — consider if most clients are VAT vendors | VAT no. (if registered) |
| 2.4 | **Information Officer — Information Regulator** | Register the Information Officer (and any Deputy) on the Regulator's eServices portal (free) **before** processing personal information | Name + contact |
| 2.5 | **PAIA manual** | Prepare a PAIA manual (what records we hold, how to request them) and publish it on the website | Link |
| 2.6 | **Trademark** | Search and register "Biz-Assist" (name + logo) with CIPC trademarks; secure domain(s) and social handles | ™ / ® |
| 2.7 | **B-BBEE** | As an Exempted Micro Enterprise (turnover < R10m), use a sworn B-BBEE affidavit — clients supplying government/corporates will ask | Affidavit on request |
| 2.8 | **Business bank account** | Separate company account; no mixing with personal funds | — |
| 2.9 | **Payment / messaging providers** | Yoco/PayFast merchant account for *our own* subscription billing; Meta Business verification for WhatsApp | — |
| 2.10 | **Founder's employment approval** | If any founder/director is a public servant: **Section 30 Public Service Act approval before any work or income**; no business with any organ of state. See `business/private/section-30-application-guide.md` | — |
| 2.11 | **Employment (when hiring)** | UIF, SDL (if payroll > R500k/yr), COIDA, PAYE | — |

---

## 3. POPIA — what the platform must do

### 3.1 Operator duties (s20–21)
- Every client accepts a written **Operator Agreement** at sign-up (click-accept, versioned, timestamped). It must cover:
  - processing only on the client's instructions and for providing the service;
  - confidentiality of staff and sub-operators;
  - security safeguards (s19) — see §6;
  - notifying the client **without undue delay** of any security compromise (so the client can notify under s22);
  - assisting the client with data-subject access, correction and deletion requests;
  - list of **sub-operators** (hosting, storage, AI, messaging, email, payments) and notice of changes;
  - cross-border transfer basis (§3.3);
  - **return and certified destruction** of all personal information on termination, free of charge, with a stated timeline (see §5).

### 3.2 Biz-Assist as responsible party (our own users)
- Privacy notice (s18) at sign-up: what we collect, why, sub-operators, rights, Information Officer contact.
- Lawful basis for each processing purpose recorded.
- **Direct marketing by electronic means (s69)** — WhatsApp/email/SMS marketing to *non-customers* only with prior opt-in consent; to existing customers only for similar products with an opt-out on every message.
- Breach response plan (s22): detect → contain → assess → notify the Regulator and affected parties as soon as reasonably possible → record.

### 3.3 Cross-border transfers (s72) — *easy to forget*
Personal information leaves South Africa through: **Railway** (hosting/DB), **Cloudflare R2** (files), **Anthropic** (AI), **Meta** (WhatsApp), email provider. Requirements:
- Document each transfer and its legal basis (binding agreement with adequate protection / data-processing terms of the provider).
- Disclose the countries and providers in the privacy notice and Operator Agreement.
- Minimise what is sent to the AI: send **computed metrics and the minimum text needed**, never full customer lists or bank data. Confirm the AI provider's commercial API terms on data retention/training and record them.
- Consider SA or nearest-region hosting for the database when the client base grows.

### 3.4 Clients' customers (data subjects)
- WhatsApp opt-in captured per customer (`consents` table) with source and timestamp.
- Per-customer export and delete available to the client.
- No marketing templates sent without opt-in.

---

## 4. Terms of Service — required clauses

1. **Service description** — software only; Biz-Assist is not a party to any transaction between users and their customers.
2. **Client responsibilities** — accuracy of invoices/VAT, lawful basis for their customers' data, WhatsApp opt-ins, their own statutory record-keeping.
3. **Not accounting/tax/legal advice** — reports and AI outputs are aids; the client remains responsible and should use a registered accountant/tax practitioner.
4. **No procurement or tender advice** — Biz-Assist provides software only; it offers no tender, bid or procurement services, and staff never prepare, review or price bids for clients.
5. **AI-generated content** — clearly labelled; the user must review before sending.
6. **Limitation of liability** — capped (e.g. fees paid in the previous 12 months); no liability for indirect loss, the client's business decisions, deliveries, payments or disputes.
7. **Indemnity** — client indemnifies Biz-Assist for claims arising from the client's own dealings and content.
8. **Payments** — funds from Yoco/PayFast settle directly to the client's own merchant account; Biz-Assist never holds client money.
9. **Cancellation** — cancel any time (pitch promise); what happens next as in §5.
10. **Data ownership** — client owns their data; Biz-Assist uses it only to provide the service (and aggregated, anonymised statistics if stated).
11. **Disclosure rule** — client data released only to the client, with written consent, or under legal compulsion (§7).
12. **Fees for legal requests** — reasonable fee for time spent on subpoenas/legal requests.
13. **Acceptable use** — no unlawful, fraudulent or spam use; we may suspend for abuse.
14. **Service levels & support** — realistic uptime target and support hours; scheduled maintenance notice.
15. **Changes to terms** — notice period (e.g. 30 days) and right to cancel.
16. **Governing law** — South Africa; dispute escalation (negotiation → mediation → courts/arbitration).

### Statutes that touch the ToS — *easy to forget*
- **ECTA s43** — the website must display: full legal name and legal status, physical and postal address, contact details, registration number, a description of the service, full price incl. VAT and any fees, cancellation/refund policy, privacy policy, and security procedures for payments.
- **ECTA s44** — consumers (natural persons, e.g. sole traders) may have a **7-day cooling-off right** on electronic transactions. Build it into the subscription flow (free trial or refund within 7 days).
- **Consumer Protection Act** — protects natural persons and small juristic persons (turnover/asset value below the CPA threshold, currently R2 million — confirm). Plain-language terms; no unfair or hidden terms; fixed-term contracts max 24 months with cancellation rights. Month-to-month, cancel-anytime keeps us safe.

---

## 5. Offboarding, retention and deletion

| Step | Rule |
|---|---|
| Cancel | Any time, from settings. Confirmation shown + emailed |
| Read-only period | **60 days**: full read and export, no new documents |
| Full export | One click, free, available at any time: PDFs (invoices, quotes, DNs, credit notes, statements), CSV/XLSX (customers, payments, bank recon), attachments (signed DNs), accountant pack |
| Archive plan (optional, paid) | Read-only storage for 5–7 years so the client meets SARS (5 yrs) / Companies Act (7 yrs) record-keeping |
| Deletion | After the read-only period: delete all client data; backups expire on the normal rolling schedule (state the maximum, e.g. 35 days); email a **deletion confirmation** |
| What we keep | Our own invoices to the client, account metadata, and a minimal audit log (created / cancelled / export / deletion dates) |
| Legal hold | Overrides deletion where we are notified of litigation or a legal request (§7) |
| Client's duty | At cancellation the UI must tell the client: *"You must keep your business records for at least 5 years (SARS) / 7 years (companies). Export now or choose the Archive plan."* |

---

## 6. Security safeguards (POPIA s19)

- TLS everywhere; database and file storage encrypted at rest.
- Per-business payment keys encrypted with `FIELD_ENCRYPTION_KEY`; secrets only in environment variables.
- Strict tenant isolation (`business_id` on every query; automated tests).
- Role-based access (owner / admin / staff / accountant read-only); MFA available for owners.
- Append-only, hash-chained audit trail of document events.
- Mask phone numbers, emails and bank details in logs.
- Daily backups, tested restore; documented retention.
- Webhook signature verification (WhatsApp, Yoco, PayFast) and idempotency.
- Rate limiting, brute-force protection, dependency updates, yearly penetration test once revenue allows.
- Incident response runbook (who, how, when to notify).
- **PCI-DSS**: card data never touches our servers (hosted checkout only) — keep it that way.

---

## 7. Disputes between clients & legal requests

**Principle:** neutral record-keeper. Never a party, never a judge, never passing one client's data to another.

Procedure when a dispute, attorney's letter, subpoena or PAIA request arrives:
1. Log it (`disclosure_log`); do not comment on the merits.
2. Place a **legal hold** on the relevant records.
3. Inform the affected client unless the law prohibits it.
4. Release data only to the client, with the client's written consent, or under a valid court order/subpoena/PAIA decision. Verify authenticity first.
5. Record exactly what was released, to whom, when and on what basis.
6. Charge the published fee for time spent.

Product support for disputes: tamper-evident history, signed delivery notes, payment confirmations, WhatsApp delivery/read receipts, and a **certified "Document history report"** the client can use as evidence (electronic records are admissible under ECTA).

---

## 8. Payments compliance

- Each client uses **their own** Yoco/PayFast merchant account; money never passes through Biz-Assist (avoids acting as a payment intermediary).
- A payment is "paid" only after a verified webhook/ITN or confirmed bank match.
- Refunds through the provider's API/dashboard; chargebacks recorded as reversals that reopen the invoice.
- Our own subscription billing: clear pricing incl. VAT, invoices that meet SARS tax-invoice rules, cancellation per §5.

---

## 9. Tax-invoice and SARS readiness

- Tax invoices meet the VAT Act requirements (see CLAUDE.md §5) — the client is responsible for correctness; we provide compliant templates.
- **SARS e-invoicing** — SARS has announced plans for e-invoicing and real-time VAT reporting (target around 2028). Keep invoice data structured, immutable and exportable so we can integrate when the specification is published.

---

## 10. Insurance & risk

- Professional indemnity insurance (software errors, advice claims).
- Cyber liability insurance (breach response, notification costs).
- Review cover annually as client numbers grow.

---

## 11. Documents to produce (checklist)

- [ ] Terms of Service
- [ ] Operator Agreement (POPIA s21) incl. sub-operator list
- [ ] Privacy Policy / POPIA notice (incl. cross-border transfers)
- [ ] PAIA manual
- [ ] Cookie notice (if analytics cookies are used)
- [ ] Acceptable Use Policy
- [ ] Refund & cancellation policy (incl. ECTA 7-day cooling-off)
- [ ] Breach response plan & register
- [ ] Legal request / disclosure procedure (§7)
- [ ] Data retention & deletion schedule (§5)
- [ ] Trust & Compliance web page
