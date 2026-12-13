import { z } from "zod";
import { formatPhone, normalizePhone, parseMoneyInput } from "@/lib/format";

// Shared by forms (input validation) and API responses (output validation).
// Keep in step with backend/app/schemas.

export const roleSchema = z.enum(["owner", "admin", "staff", "accountant"]);
export type Role = z.infer<typeof roleSchema>;

export const userSchema = z.object({
  id: z.uuid(),
  email: z.string(),
  name: z.string(),
  phone: z.string().nullable(),
});

export const businessSummarySchema = z.object({
  id: z.uuid(),
  name: z.string(),
  logo_url: z.string().nullable(),
  role: roleSchema,
});

export const meSchema = z.object({
  user: userSchema,
  businesses: z.array(businessSummarySchema),
});

export const bankDetailsSchema = z.object({
  bank_name: z.string(),
  account_holder: z.string(),
  account_number: z.string(),
  branch_code: z.string(),
  account_type: z.string(),
});

const text = (max: number) => z.string().trim().max(max);
const isEmail = (v: string) => z.email().safeParse(v).success;

/**
 * Business profile form. Fields are flat strings so React Hook Form can bind them directly;
 * `toBusinessPayload` turns them into the API shape (empty -> null, bank fields -> object).
 */
export const businessFormSchema = z
  .object({
    name: z.string().trim().min(1, "Registered business name is required").max(200),
    trading_name: text(200),
    reg_no: text(50),
    address: text(1000),
    email: z.string().trim().refine((v) => v === "" || isEmail(v), "Enter a valid email"),
    phone: text(32),
    vat_registered: z.boolean(),
    vat_no: z.string().trim(),
    payment_terms_days: z
      .number({ error: "Enter a number of days" })
      .int("Whole days only")
      .min(0, "Can't be negative")
      .max(365, "At most 365 days"),
    bank_name: text(200),
    account_holder: text(200),
    account_number: z.string().trim(),
    branch_code: z.string().trim(),
    account_type: text(50),
    brand_color: z.string().regex(/^#[0-9A-Fa-f]{6}$/, "Pick a colour"),
    invoice_prefix: z.string().regex(/^[A-Z]{2,6}$/, "2–6 capital letters"),
    quote_prefix: z.string().regex(/^[A-Z]{2,6}$/, "2–6 capital letters"),
  })
  .superRefine((v, ctx) => {
    const issue = (path: string, message: string) =>
      ctx.addIssue({ code: "custom", path: [path], message });

    if (v.vat_registered && !v.vat_no) issue("vat_no", "VAT number is required");
    if (v.vat_no && !/^4\d{9}$/.test(v.vat_no)) {
      issue("vat_no", "SA VAT numbers are 10 digits starting with 4");
    }

    // Bank details are optional, but all-or-nothing.
    const bankStarted = [v.bank_name, v.account_holder, v.account_number, v.branch_code].some(Boolean);
    if (bankStarted) {
      if (!v.bank_name) issue("bank_name", "Bank name is required");
      if (!v.account_holder) issue("account_holder", "Account holder is required");
      if (!/^\d{6,16}$/.test(v.account_number)) issue("account_number", "6–16 digits, no spaces");
      if (!/^\d{6}$/.test(v.branch_code)) issue("branch_code", "Branch code is 6 digits");
    }
  });

export type BusinessFormValues = z.infer<typeof businessFormSchema>;

export const emptyBusinessForm: BusinessFormValues = {
  name: "",
  trading_name: "",
  reg_no: "",
  address: "",
  email: "",
  phone: "",
  vat_registered: false,
  vat_no: "",
  payment_terms_days: 30,
  bank_name: "",
  account_holder: "",
  account_number: "",
  branch_code: "",
  account_type: "Current",
  brand_color: "#3B6EF6",
  invoice_prefix: "INV",
  quote_prefix: "QUO",
};

export type BankDetails = z.infer<typeof bankDetailsSchema>;

/** The JSON body for POST /businesses and PATCH /business. */
export type BusinessPayload = {
  name: string;
  trading_name: string | null;
  reg_no: string | null;
  address: string | null;
  email: string | null;
  phone: string | null;
  vat_registered: boolean;
  vat_no: string | null;
  payment_terms_days: number;
  bank_details: BankDetails | null;
  brand_color: string;
  invoice_prefix: string;
  quote_prefix: string;
};

const orNull = (v: string) => (v === "" ? null : v);

export function toBusinessPayload(v: BusinessFormValues): BusinessPayload {
  return {
    name: v.name,
    trading_name: orNull(v.trading_name),
    reg_no: orNull(v.reg_no),
    address: orNull(v.address),
    email: orNull(v.email),
    phone: orNull(v.phone),
    vat_registered: v.vat_registered,
    vat_no: orNull(v.vat_no),
    payment_terms_days: v.payment_terms_days,
    bank_details: v.bank_name
      ? {
          bank_name: v.bank_name,
          account_holder: v.account_holder,
          account_number: v.account_number,
          branch_code: v.branch_code,
          account_type: v.account_type || "Current",
        }
      : null,
    brand_color: v.brand_color,
    invoice_prefix: v.invoice_prefix,
    quote_prefix: v.quote_prefix,
  };
}

export function toBusinessForm(b: Business): BusinessFormValues {
  return {
    name: b.name,
    trading_name: b.trading_name ?? "",
    reg_no: b.reg_no ?? "",
    address: b.address ?? "",
    email: b.email ?? "",
    phone: b.phone ?? "",
    vat_registered: b.vat_registered,
    vat_no: b.vat_no ?? "",
    payment_terms_days: b.payment_terms_days,
    bank_name: b.bank_details?.bank_name ?? "",
    account_holder: b.bank_details?.account_holder ?? "",
    account_number: b.bank_details?.account_number ?? "",
    branch_code: b.bank_details?.branch_code ?? "",
    account_type: b.bank_details?.account_type ?? "Current",
    brand_color: b.brand_color,
    invoice_prefix: b.invoice_prefix,
    quote_prefix: b.quote_prefix,
  };
}

export const businessSchema = z.object({
  id: z.uuid(),
  name: z.string(),
  trading_name: z.string().nullable(),
  reg_no: z.string().nullable(),
  vat_registered: z.boolean(),
  vat_no: z.string().nullable(),
  address: z.string().nullable(),
  email: z.string().nullable(),
  phone: z.string().nullable(),
  logo_url: z.string().nullable(),
  bank_details: bankDetailsSchema.nullable(),
  brand_color: z.string(),
  invoice_prefix: z.string(),
  quote_prefix: z.string(),
  credit_note_prefix: z.string(),
  payment_terms_days: z.number(),
  currency: z.string(),
  wa_auto_reminders: z.boolean(),
  wa_monthly_report: z.boolean(),
  role: roleSchema.nullable(),
});

export const loginSchema = z.object({
  email: z.email("Enter a valid email"),
  password: z.string().min(1, "Enter your password"),
});

export const registerSchema = z.object({
  name: z.string().trim().min(1, "Your name is required").max(200),
  email: z.email("Enter a valid email"),
  password: z.string().min(8, "At least 8 characters").max(128),
});

export const newPasswordSchema = z
  .object({
    password: z.string().min(8, "At least 8 characters").max(128),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "The passwords don't match" });
export type NewPasswordValues = z.infer<typeof newPasswordSchema>;

export type User = z.infer<typeof userSchema>;
export type Me = z.infer<typeof meSchema>;
export type Business = z.infer<typeof businessSchema>;
export type BusinessSummary = z.infer<typeof businessSummarySchema>;
export type LoginValues = z.infer<typeof loginSchema>;
export type RegisterValues = z.infer<typeof registerSchema>;

// --- Customers & products (milestone 2) -------------------------------------------------

/** Money arrives from the API as a decimal string ("4500.00"). */
const money = z.string().regex(/^-?\d+\.\d{2}$/);

export const pageSchema = <T extends z.ZodType>(item: T) =>
  z.object({ items: z.array(item), total: z.number(), limit: z.number(), offset: z.number() });

export const customerSchema = z.object({
  id: z.uuid(),
  name: z.string(),
  contact_person: z.string().nullable(),
  email: z.string().nullable(),
  phone_whatsapp: z.string().nullable(),
  address: z.string().nullable(),
  vat_no: z.string().nullable(),
  tags: z.array(z.string()),
  notes: z.string().nullable(),
  credit_limit: money.nullable(),
  whatsapp_opt_in: z.boolean(),
  whatsapp_opt_in_at: z.string().nullable(),
  /** Set when they replied STOP: nothing is sent to them until START (POPIA). */
  whatsapp_opted_out_at: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Customer = z.infer<typeof customerSchema>;

export const productSchema = z.object({
  id: z.uuid(),
  name: z.string(),
  description: z.string().nullable(),
  unit: z.string(),
  unit_price: money,
  vat_applicable: z.boolean(),
  active: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Product = z.infer<typeof productSchema>;

export const importResultSchema = z.object({
  dry_run: z.boolean(),
  total_rows: z.number(),
  valid: z.number(),
  created: z.number(),
  duplicates: z.number(),
  errors: z.array(z.object({ row: z.number(), field: z.string().nullable(), message: z.string() })),
  unmapped_columns: z.array(z.string()),
  preview: z.array(z.record(z.string(), z.unknown())),
});
export type ImportResult = z.infer<typeof importResultSchema>;

const moneyInput = (label: string, { required }: { required: boolean }) =>
  z.string().trim().superRefine((v, ctx) => {
    if (!v) {
      if (required) ctx.addIssue({ code: "custom", message: `${label} is required` });
      return;
    }
    const parsed = parseMoneyInput(v);
    if (parsed === null) ctx.addIssue({ code: "custom", message: "Enter an amount like 1 250,00" });
    else if (Number(parsed) < 0) ctx.addIssue({ code: "custom", message: "Can't be negative" });
  });

export const customerFormSchema = z.object({
  name: z.string().trim().min(1, "Customer name is required").max(200),
  contact_person: z.string().trim().max(200),
  email: z.string().trim().refine((v) => v === "" || isEmail(v), "Enter a valid email"),
  phone_whatsapp: z
    .string()
    .trim()
    .refine((v) => v === "" || normalizePhone(v) !== null, "Use 082 123 4567 or +27 82 123 4567"),
  address: z.string().trim().max(1000),
  vat_no: z
    .string()
    .trim()
    .refine((v) => v === "" || /^4\d{9}$/.test(v.replace(/\s/g, "")), "10 digits starting with 4"),
  tags: z.array(z.string()).max(20, "At most 20 tags"),
  notes: z.string().trim().max(5000),
  credit_limit: moneyInput("Credit limit", { required: false }),
  whatsapp_opt_in: z.boolean(),
});
export type CustomerFormValues = z.infer<typeof customerFormSchema>;

export const emptyCustomerForm: CustomerFormValues = {
  name: "",
  contact_person: "",
  email: "",
  phone_whatsapp: "",
  address: "",
  vat_no: "",
  tags: [],
  notes: "",
  credit_limit: "",
  whatsapp_opt_in: false,
};

export function toCustomerForm(c: Customer): CustomerFormValues {
  return {
    name: c.name,
    contact_person: c.contact_person ?? "",
    email: c.email ?? "",
    phone_whatsapp: c.phone_whatsapp ? formatPhone(c.phone_whatsapp) : "",
    address: c.address ?? "",
    vat_no: c.vat_no ?? "",
    tags: c.tags,
    notes: c.notes ?? "",
    credit_limit: c.credit_limit ?? "",
    whatsapp_opt_in: c.whatsapp_opt_in,
  };
}

export function toCustomerPayload(v: CustomerFormValues) {
  return {
    name: v.name,
    contact_person: orNull(v.contact_person),
    email: orNull(v.email),
    phone_whatsapp: orNull(v.phone_whatsapp),
    address: orNull(v.address),
    vat_no: orNull(v.vat_no.replace(/\s/g, "")),
    tags: v.tags,
    notes: orNull(v.notes),
    credit_limit: v.credit_limit ? parseMoneyInput(v.credit_limit) : null,
    whatsapp_opt_in: v.whatsapp_opt_in,
  };
}
export type CustomerPayload = ReturnType<typeof toCustomerPayload>;

export const productFormSchema = z.object({
  name: z.string().trim().min(1, "Name is required").max(200),
  description: z.string().trim().max(2000),
  unit: z.string().trim().max(20),
  unit_price: moneyInput("Price", { required: true }),
  vat_applicable: z.boolean(),
  active: z.boolean(),
});
export type ProductFormValues = z.infer<typeof productFormSchema>;

export const emptyProductForm: ProductFormValues = {
  name: "",
  description: "",
  unit: "each",
  unit_price: "",
  vat_applicable: true,
  active: true,
};

export function toProductForm(p: Product): ProductFormValues {
  return {
    name: p.name,
    description: p.description ?? "",
    unit: p.unit,
    unit_price: p.unit_price.replace(".", ","),
    vat_applicable: p.vat_applicable,
    active: p.active,
  };
}

export function toProductPayload(v: ProductFormValues) {
  return {
    name: v.name,
    description: orNull(v.description),
    unit: v.unit || "each",
    unit_price: parseMoneyInput(v.unit_price) ?? "0.00",
    vat_applicable: v.vat_applicable,
    active: v.active,
  };
}
export type ProductPayload = ReturnType<typeof toProductPayload>;

// --- Quotes & invoices (milestone 3) ----------------------------------------------------

const decimalStr = z.string(); // "2.5", "15", "0"

export const quoteStatusSchema = z.enum(["draft", "sent", "accepted", "declined", "expired", "converted"]);
export const invoiceStatusSchema = z.enum(["draft", "sent", "partially_paid", "paid", "overdue", "credited", "void"]);
export type QuoteStatus = z.infer<typeof quoteStatusSchema>;
export type InvoiceStatus = z.infer<typeof invoiceStatusSchema>;

export const lineSchema = z.object({
  id: z.uuid(),
  position: z.number(),
  product_id: z.uuid().nullable(),
  description: z.string(),
  unit: z.string().nullable(),
  qty: decimalStr,
  unit_price: money,
  discount_pct: decimalStr,
  vat_rate: decimalStr,
  line_total: money,
});
export type DocumentLine = z.infer<typeof lineSchema>;

const customerRefSchema = z.object({
  id: z.uuid(),
  name: z.string(),
  contact_person: z.string().nullable(),
  email: z.string().nullable(),
  phone_whatsapp: z.string().nullable(),
  address: z.string().nullable(),
  vat_no: z.string().nullable(),
  whatsapp_opt_in: z.boolean(),
});

const documentBase = {
  id: z.uuid(),
  number: z.string().nullable(),
  customer: customerRefSchema,
  issue_date: z.string(),
  subtotal: money,
  vat_total: money,
  total: money,
  notes: z.string().nullable(),
  terms: z.string().nullable(),
  sent_at: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  lines: z.array(lineSchema),
  vat_breakdown: z.array(z.object({ rate: decimalStr, net: money, vat: money })),
};

export const quoteSchema = z.object({
  ...documentBase,
  status: quoteStatusSchema,
  valid_until: z.string(),
  accepted_at: z.string().nullable(),
  declined_at: z.string().nullable(),
  converted_invoice_id: z.uuid().nullable(),
});
export type Quote = z.infer<typeof quoteSchema>;

export const paymentMethodSchema = z.enum(["eft", "cash", "card", "payment_link", "other"]);
export type PaymentMethod = z.infer<typeof paymentMethodSchema>;

export const paymentSchema = z.object({
  id: z.uuid(),
  invoice_id: z.uuid(),
  amount: money,
  method: paymentMethodSchema,
  reference: z.string().nullable(),
  paid_at: z.string(),
  created_at: z.string(),
  provider: z.string().nullable().optional(),
});
export type Payment = z.infer<typeof paymentSchema>;

export const invoiceSchema = z.object({
  ...documentBase,
  status: invoiceStatusSchema,
  due_date: z.string(),
  days_overdue: z.number(),
  amount_paid: money,
  amount_credited: money,
  balance: money,
  source_quote_id: z.uuid().nullable(),
  voided_at: z.string().nullable(),
  void_reason: z.string().nullable(),
  payments: z.array(paymentSchema),
  credit_notes: z.array(
    z.object({ id: z.uuid(), number: z.string(), issue_date: z.string(), total: money, reason: z.string() }),
  ),
});
export type Invoice = z.infer<typeof invoiceSchema>;

export const quoteListItemSchema = z.object({
  id: z.uuid(),
  number: z.string().nullable(),
  status: quoteStatusSchema,
  customer_id: z.uuid(),
  customer_name: z.string(),
  issue_date: z.string(),
  valid_until: z.string(),
  total: money,
});
export type QuoteListItem = z.infer<typeof quoteListItemSchema>;

export const invoiceListItemSchema = z.object({
  id: z.uuid(),
  number: z.string().nullable(),
  status: invoiceStatusSchema,
  customer_id: z.uuid(),
  customer_name: z.string(),
  issue_date: z.string(),
  due_date: z.string(),
  days_overdue: z.number(),
  total: money,
  balance: money,
});
export type InvoiceListItem = z.infer<typeof invoiceListItemSchema>;

export const invoiceSummarySchema = z.object({
  outstanding: money,
  overdue: money,
  unpaid_count: z.number(),
  overdue_count: z.number(),
  draft_count: z.number(),
  paid_last_30_days: money,
});
export type InvoiceSummary = z.infer<typeof invoiceSummarySchema>;

// Editor form. Numbers stay strings while typing ("2,5", "4 500,00") and are parsed on save.
const qtyInput = z
  .string()
  .trim()
  .refine((v) => /^\d+([.,]\d{1,3})?$/.test(v) && Number(v.replace(",", ".")) > 0, "Qty > 0");
const pctInput = z
  .string()
  .trim()
  .refine((v) => v === "" || (/^\d+([.,]\d{1,2})?$/.test(v) && Number(v.replace(",", ".")) <= 100), "0–100");

export const lineFormSchema = z.object({
  key: z.string(),
  product_id: z.string().nullable(),
  description: z.string().trim().min(1, "Describe the item").max(2000),
  unit: z.string().trim().max(20),
  qty: qtyInput,
  unit_price: moneyInput("Price", { required: true }),
  discount_pct: pctInput,
  vat_applicable: z.boolean(),
});
export type LineFormValues = z.infer<typeof lineFormSchema>;

export const documentFormSchema = z
  .object({
    customer_id: z.string().min(1, "Choose a customer"),
    issue_date: z.string().min(1, "Required"),
    end_date: z.string().min(1, "Required"), // valid_until (quote) or due_date (invoice)
    lines: z.array(lineFormSchema).max(200),
    notes: z.string().max(5000),
    terms: z.string().max(5000),
  })
  .refine((v) => v.end_date >= v.issue_date, { path: ["end_date"], message: "Can't be before the issue date" });
export type DocumentFormValues = z.infer<typeof documentFormSchema>;

export type DocumentPayload = {
  customer_id: string;
  issue_date: string;
  valid_until?: string;
  due_date?: string;
  lines: {
    product_id: string | null;
    description: string;
    unit: string | null;
    qty: string;
    unit_price: string;
    discount_pct: string;
    vat_applicable: boolean;
  }[];
  notes: string | null;
  terms: string | null;
};

export function toDocumentPayload(kind: "quote" | "invoice", v: DocumentFormValues): DocumentPayload {
  return {
    customer_id: v.customer_id,
    issue_date: v.issue_date,
    ...(kind === "quote" ? { valid_until: v.end_date } : { due_date: v.end_date }),
    lines: v.lines.map((l) => ({
      product_id: l.product_id,
      description: l.description.trim(),
      unit: l.unit.trim() || null,
      qty: l.qty.replace(",", "."),
      unit_price: parseMoneyInput(l.unit_price) ?? "0.00",
      discount_pct: (l.discount_pct || "0").replace(",", "."),
      vat_applicable: l.vat_applicable,
    })),
    notes: orNull(v.notes.trim()),
    terms: orNull(v.terms.trim()),
  };
}

export function toDocumentForm(doc: Quote | Invoice, kind: "quote" | "invoice"): DocumentFormValues {
  return {
    customer_id: doc.customer.id,
    issue_date: doc.issue_date,
    end_date: kind === "quote" ? (doc as Quote).valid_until : (doc as Invoice).due_date,
    lines: doc.lines.map((l) => ({
      key: l.id,
      product_id: l.product_id,
      description: l.description,
      unit: l.unit ?? "",
      qty: l.qty.replace(".", ","),
      unit_price: l.unit_price.replace(".", ","),
      discount_pct: l.discount_pct === "0" ? "" : l.discount_pct.replace(".", ","),
      vat_applicable: Number(l.vat_rate) > 0,
    })),
    notes: doc.notes ?? "",
    terms: doc.terms ?? "",
  };
}

// --- Credit notes, debtors, reminders (milestone 4) -------------------------------------

export const creditNoteRefSchema = z.object({
  id: z.uuid(),
  number: z.string(),
  issue_date: z.string(),
  total: money,
  reason: z.string(),
});

export const creditNoteSchema = z.object({
  id: z.uuid(),
  number: z.string(),
  invoice_id: z.uuid(),
  invoice_number: z.string(),
  customer: customerRefSchema,
  issue_date: z.string(),
  reason: z.string(),
  subtotal: money,
  vat_total: money,
  total: money,
  lines: z.array(lineSchema),
  vat_breakdown: z.array(z.object({ rate: decimalStr, net: money, vat: money })),
  created_at: z.string(),
});
export type CreditNote = z.infer<typeof creditNoteSchema>;

export const ageingSchema = z.object({
  current: money,
  d30: money,
  d60: money,
  d90: money,
  d120: money,
  total: money,
  overdue: money,
});
export type Ageing = z.infer<typeof ageingSchema>;

export const ageingReportSchema = z.object({
  as_of: z.string(),
  totals: ageingSchema,
  customers: z.array(
    z.object({
      customer_id: z.uuid(),
      name: z.string(),
      phone_whatsapp: z.string().nullable(),
      whatsapp_opt_in: z.boolean(),
      email: z.string().nullable(),
      invoices: z.number(),
      oldest_due: z.string(),
      days_overdue: z.number(),
      ageing: ageingSchema,
    }),
  ),
});
export type AgeingReport = z.infer<typeof ageingReportSchema>;

export const statementSchema = z.object({
  customer_id: z.uuid(),
  start: z.string(),
  end: z.string(),
  opening_balance: money,
  closing_balance: money,
  lines: z.array(
    z.object({
      date: z.string(),
      kind: z.string(),
      reference: z.string(),
      description: z.string(),
      debit: money,
      credit: money,
      balance: money,
    }),
  ),
  ageing: ageingSchema,
});
export type Statement = z.infer<typeof statementSchema>;

export const reminderToneSchema = z.enum(["friendly", "firm", "final"]);
export const reminderChannelSchema = z.enum(["whatsapp", "email"]);
export type ReminderTone = z.infer<typeof reminderToneSchema>;

export const reminderRuleSchema = z.object({
  id: z.uuid(),
  days_offset: z.number(),
  tone: reminderToneSchema,
  channel: reminderChannelSchema,
  active: z.boolean(),
});
export type ReminderRule = z.infer<typeof reminderRuleSchema>;

export const reminderSchema = z.object({
  id: z.uuid(),
  invoice_id: z.uuid(),
  invoice_number: z.string(),
  customer_id: z.uuid(),
  customer_name: z.string(),
  phone_whatsapp: z.string().nullable(),
  email: z.string().nullable(),
  balance: money,
  days_overdue: z.number(),
  channel: reminderChannelSchema,
  tone: reminderToneSchema,
  status: z.enum(["due", "sent", "skipped"]),
  message: z.string(),
  skip_reason: z.string().nullable(),
  created_at: z.string(),
  sent_at: z.string().nullable(),
});
export type Reminder = z.infer<typeof reminderSchema>;

// --- Dashboard & monthly reports (milestone 5) --------------------------------------------

const ratio = z.number().nullable();

export const metricsSchema = z.object({
  period: z.string(),
  start: z.string(),
  end: z.string(),
  partial: z.boolean(),
  revenue: money,
  invoiced: money,
  collected: money,
  collection_rate: ratio,
  outstanding: money,
  overdue: money,
  dso_days: z.number().nullable(),
  invoice_count: z.number(),
  average_invoice: money.nullable(),
  quotes_sent: z.number(),
  quote_conversion: ratio,
  avg_days_to_accept: z.number().nullable(),
  active_customers: z.number(),
  new_customers: z.number(),
  top_customers: z.array(z.object({ name: z.string(), revenue: money, share: ratio })),
  top_products: z.array(z.object({ name: z.string(), revenue: money, share: ratio })),
  ageing: z.object({ current: money, d30: money, d60: money, d90: money, d120: money }),
  trend: z.array(z.object({ period: z.string(), revenue: money, invoiced: money, collected: money })),
  change: z.object({
    revenue_mom: ratio,
    revenue_yoy: ratio,
    collected_mom: ratio,
    collected_yoy: ratio,
  }),
});
export type Metrics = z.infer<typeof metricsSchema>;

export const dashboardSchema = z.object({
  metrics: metricsSchema,
  has_activity: z.boolean(),
  ai_enabled: z.boolean(),
});

export const monthlyReportSchema = z.object({
  id: z.uuid(),
  period: z.string(),
  label: z.string(),
  metrics: metricsSchema,
  narrative: z.string(),
  recommendations: z.array(z.object({ title: z.string(), detail: z.string() })),
  narrative_source: z.enum(["claude", "rules"]),
  model: z.string().nullable(),
  generated_at: z.string(),
});
export type MonthlyReport = z.infer<typeof monthlyReportSchema>;

export const monthlyReportItemSchema = z.object({
  period: z.string(),
  label: z.string(),
  revenue: money,
  collected: money,
  overdue: money,
  partial: z.boolean(),
  narrative_source: z.enum(["claude", "rules"]),
  generated_at: z.string(),
});
export type MonthlyReportItem = z.infer<typeof monthlyReportItemSchema>;

// --- AI Writer (milestone 6) ----------------------------------------------------------------

export const aiKindSchema = z.enum([
  "proposal",
  "cover_letter",
  "payment_reminder",
  "follow_up",
  "quotation_response",
  "price_increase",
  "letter",
]);
export type AiKind = z.infer<typeof aiKindSchema>;
export const aiStatusSchema = z.enum(["draft", "final", "template"]);

export const aiDocumentSchema = z.object({
  id: z.uuid(),
  kind: aiKindSchema,
  status: aiStatusSchema,
  title: z.string(),
  customer_id: z.uuid().nullable(),
  customer_name: z.string().nullable(),
  prompt_inputs: z.record(z.string(), z.unknown()),
  content_md: z.string(),
  model: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type AiDocument = z.infer<typeof aiDocumentSchema>;

export const aiDocumentItemSchema = z.object({
  id: z.uuid(),
  kind: aiKindSchema,
  status: aiStatusSchema,
  title: z.string(),
  customer_name: z.string().nullable(),
  updated_at: z.string(),
});
export type AiDocumentItem = z.infer<typeof aiDocumentItemSchema>;

export const suggestedLineSchema = z.object({
  product_id: z.uuid().nullable(),
  description: z.string(),
  qty: z.string(),
  unit: z.string().nullable(),
  unit_price: money.nullable(),
  vat_applicable: z.boolean(),
});
export type SuggestedLine = z.infer<typeof suggestedLineSchema>;

export const quoteFromTextSchema = z.object({
  lines: z.array(suggestedLineSchema),
  assumptions: z.array(z.string()),
});

export type GeneratePayload = {
  kind: AiKind;
  customer_id?: string | null;
  quote_id?: string | null;
  invoice_id?: string | null;
  template_id?: string | null;
  brief: string;
  tone: "friendly" | "professional" | "formal" | "firm";
  language: "en" | "af" | "zu" | "xh";
  length: "short" | "standard" | "detailed";
  channel: "whatsapp" | "email";
};

// --- WhatsApp (milestone 7) ----------------------------------------------------------------

export const waStatusSchema = z.enum(["queued", "sent", "delivered", "read", "failed", "received"]);
export type WaStatus = z.infer<typeof waStatusSchema>;

export const waMessageSchema = z.object({
  id: z.uuid(),
  customer_id: z.uuid().nullable(),
  direction: z.enum(["inbound", "outbound"]),
  kind: z.enum(["text", "document", "template", "media"]),
  status: waStatusSchema,
  body: z.string(),
  template_name: z.string().nullable(),
  doc_type: z.string().nullable(),
  doc_id: z.uuid().nullable(),
  doc_label: z.string().nullable(),
  media_type: z.string().nullable(),
  media_filename: z.string().nullable(),
  error: z.string().nullable(),
  created_at: z.string(),
  sent_at: z.string().nullable(),
  delivered_at: z.string().nullable(),
  read_at: z.string().nullable(),
});
export type WaMessage = z.infer<typeof waMessageSchema>;

export const waConversationSchema = z.object({
  customer_id: z.uuid(),
  name: z.string(),
  phone: z.string().nullable(),
  opt_in: z.boolean(),
  last: waMessageSchema,
  unread: z.number(),
  window_open_until: z.string().nullable(),
});
export type WaConversation = z.infer<typeof waConversationSchema>;

export const waThreadSchema = z.object({
  customer_id: z.uuid(),
  name: z.string(),
  phone: z.string().nullable(),
  opt_in: z.boolean(),
  window_open_until: z.string().nullable(),
  messages: z.array(waMessageSchema),
});
export type WaThread = z.infer<typeof waThreadSchema>;

export const waTemplateSchema = z.object({
  name: z.string(),
  category: z.string(),
  body: z.string(),
  header_document: z.boolean(),
  button: z.string().nullable(),
});

export const waConfigSchema = z.object({
  enabled: z.boolean(),
  /** Plan includes sending through the API; otherwise sends open WhatsApp on the phone. */
  can_send: z.boolean(),
  display_number: z.string().nullable(),
  templates: z.array(waTemplateSchema),
  unread: z.number(),
});
export type WaConfig = z.infer<typeof waConfigSchema>;

export type WaSendPayload = {
  kind: "invoice" | "quote" | "statement" | "reminder" | "receipt";
  id: string;
  start?: string;
  end?: string;
};

export const publicDocumentSchema = z.object({
  kind: z.enum(["invoice", "quote", "statement"]),
  business_name: z.string(),
  logo_url: z.string().nullable(),
  brand_color: z.string(),
  title: z.string(),
  number: z.string().nullable(),
  customer_name: z.string(),
  status: z.string(),
  issue_date: z.string().nullable(),
  due_date: z.string().nullable(),
  total: money.nullable(),
  balance: money.nullable(),
  can_pay: z.boolean(),
  pay_provider: z.string().nullable(),
});
export type PublicDocument = z.infer<typeof publicDocumentSchema>;

// --- Online payments (milestone 8) ----------------------------------------------------------

export const paymentProviderSchema = z.enum(["yoco", "payfast"]);
export type PaymentProvider = z.infer<typeof paymentProviderSchema>;

export const paymentSettingsSchema = z.object({
  accounts: z.array(
    z.object({ provider: paymentProviderSchema, mode: z.string(), label: z.string(), created_at: z.string() }),
  ),
  preferred: paymentProviderSchema.nullable(),
  yoco_webhook_url: z.string(),
  payfast_notify_url: z.string(),
});
export type PaymentSettings = z.infer<typeof paymentSettingsSchema>;

export const paymentLinkSchema = z.object({
  id: z.uuid(),
  invoice_id: z.uuid(),
  provider: paymentProviderSchema,
  amount: money,
  status: z.enum(["open", "paid", "superseded", "attention"]),
  mode: z.string(),
  amount_received: money.nullable(),
  note: z.string().nullable(),
  paid_at: z.string().nullable(),
  created_at: z.string(),
});
export type PaymentLink = z.infer<typeof paymentLinkSchema>;

export const payActionSchema = z.object({
  provider: z.string(),
  method: z.enum(["GET", "POST"]),
  url: z.string(),
  fields: z.record(z.string(), z.string()),
});
export type PayAction = z.infer<typeof payActionSchema>;

// --- plans & billing (milestone 9) -------------------------------------------------------

export const planSchema = z.object({
  id: z.enum(["free", "starter", "pro"]),
  name: z.string(),
  price: money,
  tagline: z.string(),
  documents: z.number().nullable(),
  ai: z.number().nullable(),
  whatsapp: z.number().nullable(),
  auto_reminders: z.boolean(),
  seats: z.number(),
  bank_import: z.boolean(),
  highlights: z.array(z.string()),
});
export type Plan = z.infer<typeof planSchema>;
export type PlanId = Plan["id"];

export const billingSchema = z.object({
  plan: planSchema,
  state: z.enum(["trial", "active", "cancelled", "past_due", "free"]),
  paid_plan: z.string().nullable(),
  renews_at: z.string().nullable(),
  trial_ends_at: z.string().nullable(),
  usage_resets_at: z.string(),
  usage: z.array(
    z.object({
      quota: z.enum(["documents", "ai", "whatsapp"]),
      label: z.string(),
      used: z.number(),
      limit: z.number().nullable(),
    }),
  ),
  plans: z.array(planSchema),
  billing_enabled: z.boolean(),
});
export type Billing = z.infer<typeof billingSchema>;

export const checkoutSchema = z.object({ action: z.url(), fields: z.record(z.string(), z.string()) });
export type Checkout = z.infer<typeof checkoutSchema>;

// --- team (milestone 10) -----------------------------------------------------------------

export type InvitableRole = "admin" | "staff" | "accountant";

const inviteSchema = z.object({
  id: z.uuid(),
  email: z.string(),
  role: roleSchema,
  expires_at: z.string(),
  created_at: z.string(),
});
export type Invite = z.infer<typeof inviteSchema>;
export const newInviteSchema = inviteSchema.extend({ url: z.string() });
export type NewInvite = z.infer<typeof newInviteSchema>;

export const teamSchema = z.object({
  members: z.array(
    z.object({
      user_id: z.uuid(),
      name: z.string().nullable(),
      email: z.string(),
      role: roleSchema,
      joined_at: z.string(),
      is_you: z.boolean(),
    }),
  ),
  invites: z.array(inviteSchema),
  seats: z.number(),
  seats_used: z.number(),
});
export type Team = z.infer<typeof teamSchema>;

export const inviteInfoSchema = z.object({
  business_name: z.string(),
  invited_by: z.string().nullable(),
  email: z.string(),
  role: roleSchema,
  state: z.enum(["valid", "expired", "used", "revoked"]),
});
export type InviteInfo = z.infer<typeof inviteInfoSchema>;

// --- bank statements (milestone 11) ------------------------------------------------------

export const bankImportSchema = z.object({
  id: z.uuid(),
  filename: z.string(),
  format: z.string(),
  added: z.number(),
  duplicates: z.number(),
  debits_skipped: z.number(),
  rows_skipped: z.number(),
  created_at: z.string(),
});
export type BankImport = z.infer<typeof bankImportSchema>;

export const bankTxnStatusSchema = z.enum(["review", "matched", "ignored"]);
export type BankTxnStatus = z.infer<typeof bankTxnStatusSchema>;

export const bankTxnSchema = z.object({
  id: z.uuid(),
  posted_on: z.string(),
  description: z.string(),
  amount: money,
  status: bankTxnStatusSchema,
  invoice_id: z.uuid().nullable(),
  invoice_number: z.string().nullable(),
  customer_name: z.string().nullable(),
  suggestion: z
    .object({
      invoice_id: z.uuid(),
      number: z.string(),
      customer_name: z.string(),
      balance: money,
      confidence: z.enum(["high", "medium"]),
      reasons: z.array(z.string()),
    })
    .nullable(),
});
export type BankTxn = z.infer<typeof bankTxnSchema>;

export const bankTxnsSchema = z.object({
  items: z.array(bankTxnSchema),
  counts: z.record(bankTxnStatusSchema, z.number()),
});

export const matchManySchema = z.object({
  matched: z.number(),
  failed: z.array(z.object({ transaction_id: z.string(), error: z.string() })),
});

// --- accounting (milestone 12) -----------------------------------------------------------

const rateRowSchema = z.object({ rate: z.string(), net: money, vat: money, gross: money });
export const vatSummarySchema = z.object({
  start: z.string(),
  end: z.string(),
  vat_registered: z.boolean(),
  supplies: z.array(rateRowSchema),
  credits: z.array(rateRowSchema),
  standard_rated_net: money,
  zero_rated_net: money,
  output_vat: money,
  invoice_count: z.number(),
  credit_note_count: z.number(),
});
export type VatSummary = z.infer<typeof vatSummarySchema>;
export type ExportKind = "invoices" | "invoice-lines" | "credit-notes" | "payments" | "customers";

// --- deliveries & orders (milestones 13-14) ------------------------------------------------

export const deliveryStatusSchema = z.enum([
  "issued",
  "out_for_delivery",
  "delivered",
  "partially_delivered",
  "disputed",
  "cancelled",
]);
export type DeliveryFilter = "all" | "waiting" | "delivered" | "attention";

export const deliveryListItemSchema = z.object({
  id: z.uuid(),
  number: z.string(),
  status: deliveryStatusSchema,
  needs_check: z.boolean(),
  invoice_id: z.uuid(),
  invoice_number: z.string(),
  customer_id: z.uuid(),
  customer_name: z.string(),
  issue_date: z.string(),
  delivered_at: z.string().nullable(),
  customer_confirmed_at: z.string().nullable(),
});
export type DeliveryListItem = z.infer<typeof deliveryListItemSchema>;

export const deliverySchema = deliveryListItemSchema.extend({
  customer_phone: z.string().nullable(),
  deliver_to: z.string().nullable(),
  instructions: z.string().nullable(),
  signed_by_name: z.string().nullable(),
  captured_by: z.string().nullable(),
  gps_lat: z.string().nullable(),
  gps_lng: z.string().nullable(),
  exception_reason: z.string().nullable(),
  lines: z.array(
    z.object({
      id: z.uuid(),
      document_line_id: z.uuid(),
      description: z.string(),
      unit: z.string().nullable(),
      qty_ordered: z.string(),
      qty_delivered: z.string().nullable(),
      qty_credited: z.string(),
    }),
  ),
  files: z.array(
    z.object({ id: z.uuid(), kind: z.enum(["signature", "photo"]), source: z.string(), created_at: z.string() }),
  ),
  delivery_url: z.string(),
});
export type Delivery = z.infer<typeof deliverySchema>;

const shortLineSchema = z.object({ document_line_id: z.uuid(), description: z.string(), qty: z.string() });
export const orderSchema = z.object({
  state: z.enum(["not_tracked", "open", "needs_attention", "closed"]),
  delivery: z.enum(["none", "pending", "check", "disputed", "short", "complete"]),
  settled: z.boolean(),
  notes: z.array(deliveryListItemSchema),
  remaining: z.array(shortLineSchema),
  shortfall: z.array(shortLineSchema),
  credit_total: money.nullable(),
});
export type Order = z.infer<typeof orderSchema>;

export const attentionItemSchema = z.object({
  kind: z.enum(["disputed", "check_photo", "short_delivery", "payment", "refund", "bank"]),
  title: z.string(),
  detail: z.string(),
  href: z.string(),
  invoice_id: z.uuid().nullable(),
  delivery_note_id: z.uuid().nullable(),
  amount: money.nullable(),
  at: z.string().nullable(),
});
export type AttentionItem = z.infer<typeof attentionItemSchema>;

export const publicDeliverySchema = z.object({
  business_name: z.string(),
  logo_url: z.string().nullable(),
  brand_color: z.string(),
  number: z.string(),
  customer_name: z.string(),
  deliver_to: z.string().nullable(),
  instructions: z.string().nullable(),
  can_sign: z.boolean(),
  status: deliveryStatusSchema,
  delivered_at: z.string().nullable(),
  lines: z.array(
    z.object({
      id: z.uuid(),
      description: z.string(),
      unit: z.string().nullable(),
      qty_ordered: z.string(),
      qty_delivered: z.string().nullable(),
    }),
  ),
});
export type PublicDelivery = z.infer<typeof publicDeliverySchema>;

// --- refunds & reversals (milestone 16) ----------------------------------------------------

export const refundKindSchema = z.enum(["refund", "chargeback", "bank_reversal"]);
export type RefundKind = z.infer<typeof refundKindSchema>;
export const refundSchema = z.object({
  id: z.uuid(),
  payment_id: z.uuid(),
  kind: refundKindSchema,
  outcome: z.enum(["credit", "reopen"]),
  status: z.enum(["pending", "succeeded", "failed"]),
  amount: money,
  reason: z.string(),
  provider: z.string().nullable(),
  failure_reason: z.string().nullable(),
  effective_on: z.string().nullable(),
  credit_note_id: z.uuid().nullable(),
  created_at: z.string(),
});
export type Refund = z.infer<typeof refundSchema>;
export const refundsSchema = z.object({
  refunds: z.array(refundSchema),
  payments: z.array(z.object({ payment_id: z.uuid(), refundable: money, automatic: z.boolean() })),
});
export type RefundPayload = {
  payment_id: string;
  kind: RefundKind;
  outcome: "credit" | "reopen";
  amount: string;
  reason: string;
  through_provider: boolean;
  for_shortfall: boolean;
  effective_on: string | null;
};
