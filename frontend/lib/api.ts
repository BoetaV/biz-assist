// The single way the frontend talks to the backend (CLAUDE.md §11).
// Requests go to /api/v1 on this origin; next.config.ts proxies them to FastAPI.

import { z } from "zod";
import {
  businessSchema,
  businessSummarySchema,
  meSchema,
  userSchema,
  aiDocumentItemSchema,
  aiDocumentSchema,
  ageingReportSchema,
  quoteFromTextSchema,
  type GeneratePayload,
  dashboardSchema,
  monthlyReportItemSchema,
  monthlyReportSchema,
  creditNoteSchema,
  customerSchema,
  importResultSchema,
  reminderRuleSchema,
  reminderSchema,
  statementSchema,
  type ReminderRule,
  invoiceListItemSchema,
  invoiceSchema,
  invoiceSummarySchema,
  quoteListItemSchema,
  quoteSchema,
  type DocumentPayload,
  type PaymentMethod,
  pageSchema,
  productSchema,
  type BusinessPayload,
  type CustomerPayload,
  type ProductPayload,
  type LoginValues,
  type RegisterValues,
  publicDocumentSchema,
  waConfigSchema,
  waConversationSchema,
  waMessageSchema,
  waThreadSchema,
  type WaSendPayload,
  payActionSchema,
  paymentLinkSchema,
  paymentSettingsSchema,
  type PaymentProvider,
  billingSchema,
  checkoutSchema,
  type PlanId,
  inviteInfoSchema,
  newInviteSchema,
  teamSchema,
  type InvitableRole,
  bankImportSchema,
  bankTxnSchema,
  bankTxnsSchema,
  matchManySchema,
  vatSummarySchema,
  type BankTxnStatus,
  type ExportKind,
  attentionItemSchema,
  deliveryListItemSchema,
  deliverySchema,
  orderSchema,
  publicDeliverySchema,
  type DeliveryFilter,
  refundSchema,
  refundsSchema,
  type RefundPayload,
} from "@/lib/schemas";

const BASE = "/api/v1";
const BUSINESS_KEY = "ba_business_id";

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
    /** Machine-readable reason, e.g. "plan_limit" (402: the plan doesn't allow this). */
    public code: string | null = null,
  ) {
    super(typeof detail === "string" ? detail : `Request failed (${status})`);
  }

  get isPlanLimit(): boolean {
    return this.status === 402 && this.code === "plan_limit";
  }

  /** FastAPI 422s carry a list of field errors; turn them into one readable line. */
  get userMessage(): string {
    if (typeof this.detail === "string") return this.detail;
    if (Array.isArray(this.detail)) {
      const msgs = this.detail
        .map((d: { msg?: string }) => d.msg?.replace(/^Value error, /, ""))
        .filter(Boolean);
      if (msgs.length) return msgs.join(". ");
    }
    return "Something went wrong. Please try again.";
  }
}

export function getActiveBusinessId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(BUSINESS_KEY);
}

export function setActiveBusinessId(id: string | null) {
  if (id) window.localStorage.setItem(BUSINESS_KEY, id);
  else window.localStorage.removeItem(BUSINESS_KEY);
}

// A 401 from these means "wrong credentials", not "access token expired".
const NO_REFRESH = new Set(["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"]);

let refreshing: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  // One refresh at a time, however many requests got a 401 together.
  refreshing ??= fetch(`${BASE}/auth/refresh`, { method: "POST", credentials: "include" })
    .then((r) => r.ok)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

type RequestOptions = Omit<RequestInit, "body"> & { body?: unknown; retry?: boolean };

async function request<T>(path: string, schema: z.ZodType<T> | null, opts: RequestOptions = {}) {
  const { body, retry = true, headers, ...init } = opts;
  const h = new Headers(headers);
  const businessId = getActiveBusinessId();
  if (businessId) h.set("X-Business-Id", businessId);
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    h.set("Content-Type", "application/json");
    payload = JSON.stringify(body);
  }

  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: h,
    body: payload,
    credentials: "include",
  });

  if (res.status === 401 && retry && !NO_REFRESH.has(path)) {
    if (await refreshSession()) return request(path, schema, { ...opts, retry: false });
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.detail ?? res.statusText, data?.code ?? null);
  }
  if (res.status === 204 || schema === null) return undefined as T;
  return schema.parse(await res.json());
}

/** Same auth, tenant header and refresh handling as `request`, for non-JSON responses. */
async function requestRaw(path: string, opts: RequestOptions = {}): Promise<Response> {
  const { body, retry = true, headers, ...init } = opts;
  const h = new Headers(headers);
  const businessId = getActiveBusinessId();
  if (businessId) h.set("X-Business-Id", businessId);
  if (body !== undefined) h.set("Content-Type", "application/json");
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: h,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "include",
  });
  if (res.status === 401 && retry && (await refreshSession())) {
    return requestRaw(path, { ...opts, retry: false });
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.detail ?? res.statusText, data?.code ?? null);
  }
  return res;
}

const html = (path: string, opts?: RequestOptions) => requestRaw(path, opts).then((r) => r.text());

/** Fetch a PDF and either download it or open it in a new tab (phones open their viewer). */
export async function openPdf(kind: DocKind | "credit_note", id: string, mode: "download" | "view") {
  return openPdfPath(`${PDF_BASE[kind]}/${id}/pdf`, mode, kind);
}

const PDF_BASE = { quote: "/quotes", invoice: "/invoices", credit_note: "/credit-notes" } as const;

/** Any PDF endpoint (path without the download flag). */
export async function openPdfPath(path: string, mode: "download" | "view", fallbackName = "document") {
  // Open the tab synchronously (inside the click) so pop-up blockers allow it.
  const tab = mode === "view" ? window.open("", "_blank") : null;
  try {
    const sep = path.includes("?") ? "&" : "?";
    const res = await requestRaw(`${path}${sep}download=${mode === "download"}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    if (tab) {
      tab.location.href = url;
    } else {
      const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
      Object.assign(document.createElement("a"), { href: url, download: name ?? `${fallbackName}.pdf` }).click();
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    tab?.close();
    throw err;
  }
}

export type DocKind = "quote" | "invoice";

/** Download a file the API sends as an attachment, keeping its suggested name. */
export async function downloadFile(path: string, fallbackName: string) {
  const res = await requestRaw(path);
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const api = {
  auth: {
    signupsOpen: () => request("/auth/signups", z.object({ open: z.boolean() })),
    me: () => request("/auth/me", meSchema),
    login: (v: LoginValues) => request("/auth/login", userSchema, { method: "POST", body: v }),
    register: (v: RegisterValues) =>
      request("/auth/register", userSchema, { method: "POST", body: v }),
    logout: () => request("/auth/logout", null, { method: "POST" }),
    forgotPassword: (email: string) =>
      request("/auth/forgot-password", null, { method: "POST", body: { email } }),
    resetPassword: (token: string, password: string) =>
      request("/auth/reset-password", userSchema, { method: "POST", body: { token, password } }),
    changePassword: (current_password: string, new_password: string) =>
      request("/auth/change-password", null, { method: "POST", body: { current_password, new_password } }),
  },
  business: {
    list: () => request("/businesses", businessSummarySchema.array()),
    current: () => request("/business", businessSchema),
    create: (v: BusinessPayload) =>
      request("/businesses", businessSchema, { method: "POST", body: v }),
    update: (v: Partial<BusinessPayload>) =>
      request("/business", businessSchema, { method: "PATCH", body: v }),
    updateSettings: (v: { wa_auto_reminders?: boolean; wa_monthly_report?: boolean }) =>
      request("/business", businessSchema, { method: "PATCH", body: v }),
    uploadLogo: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return request("/business/logo", businessSchema, { method: "POST", body: form });
    },
  },
  customers: {
    list: (p: CustomerListParams) => request(`/customers${qs(p)}`, customerPage),
    tags: () => request("/customers/tags", z.array(z.string())),
    get: (id: string) => request(`/customers/${id}`, customerSchema),
    create: (v: CustomerPayload) => request("/customers", customerSchema, { method: "POST", body: v }),
    update: (id: string, v: Partial<CustomerPayload>) =>
      request(`/customers/${id}`, customerSchema, { method: "PATCH", body: v }),
    remove: (id: string) => request(`/customers/${id}`, null, { method: "DELETE" }),
    exportData: (id: string) => request(`/customers/${id}/export`, z.record(z.string(), z.unknown())),
    importCsv: (file: File, dryRun: boolean) => importCsv("customers", file, dryRun),
  },
  products: {
    list: (p: ProductListParams) => request(`/products${qs(p)}`, productPage),
    get: (id: string) => request(`/products/${id}`, productSchema),
    create: (v: ProductPayload) => request("/products", productSchema, { method: "POST", body: v }),
    update: (id: string, v: Partial<ProductPayload>) =>
      request(`/products/${id}`, productSchema, { method: "PATCH", body: v }),
    remove: (id: string) => request(`/products/${id}`, null, { method: "DELETE" }),
    importCsv: (file: File, dryRun: boolean) => importCsv("products", file, dryRun),
  },
  quotes: {
    list: (p: DocumentListParams) => request(`/quotes${qs(p)}`, pageSchema(quoteListItemSchema)),
    get: (id: string) => request(`/quotes/${id}`, quoteSchema),
    create: (v: DocumentPayload) => request("/quotes", quoteSchema, { method: "POST", body: v }),
    update: (id: string, v: DocumentPayload) => request(`/quotes/${id}`, quoteSchema, { method: "PUT", body: v }),
    remove: (id: string) => request(`/quotes/${id}`, null, { method: "DELETE" }),
    send: (id: string) => request(`/quotes/${id}/send`, quoteSchema, { method: "POST" }),
    accept: (id: string) => request(`/quotes/${id}/accept`, quoteSchema, { method: "POST" }),
    decline: (id: string) => request(`/quotes/${id}/decline`, quoteSchema, { method: "POST" }),
    convert: (id: string) => request(`/quotes/${id}/convert`, invoiceSchema, { method: "POST" }),
    duplicate: (id: string) => request(`/quotes/${id}/duplicate`, quoteSchema, { method: "POST" }),
    html: (id: string) => html(`/quotes/${id}/html`),
    preview: (v: DocumentPayload) => html("/quotes/preview", { method: "POST", body: v }),
  },
  invoices: {
    list: (p: DocumentListParams) => request(`/invoices${qs(p)}`, pageSchema(invoiceListItemSchema)),
    summary: (customerId?: string) =>
      request(`/invoices/summary${qs({ customer_id: customerId })}`, invoiceSummarySchema),
    get: (id: string) => request(`/invoices/${id}`, invoiceSchema),
    create: (v: DocumentPayload) => request("/invoices", invoiceSchema, { method: "POST", body: v }),
    update: (id: string, v: DocumentPayload) =>
      request(`/invoices/${id}`, invoiceSchema, { method: "PUT", body: v }),
    remove: (id: string) => request(`/invoices/${id}`, null, { method: "DELETE" }),
    send: (id: string) => request(`/invoices/${id}/send`, invoiceSchema, { method: "POST" }),
    void: (id: string, reason: string) =>
      request(`/invoices/${id}/void`, invoiceSchema, { method: "POST", body: { reason } }),
    duplicate: (id: string) => request(`/invoices/${id}/duplicate`, invoiceSchema, { method: "POST" }),
    recordPayment: (id: string, v: PaymentPayload) =>
      request(`/invoices/${id}/payments`, invoiceSchema, { method: "POST", body: v }),
    deletePayment: (id: string, paymentId: string) =>
      request(`/invoices/${id}/payments/${paymentId}`, invoiceSchema, { method: "DELETE" }),
    html: (id: string) => html(`/invoices/${id}/html`),
    preview: (v: DocumentPayload) => html("/invoices/preview", { method: "POST", body: v }),
    issueCreditNote: (id: string, v: { reason: string; lines: DocumentPayload["lines"] }) =>
      request(`/invoices/${id}/credit-notes`, creditNoteSchema, { method: "POST", body: v }),
    remind: (id: string) => request(`/invoices/${id}/remind`, reminderSchema, { method: "POST" }),
  },
  creditNotes: {
    get: (id: string) => request(`/credit-notes/${id}`, creditNoteSchema),
    html: (id: string) => html(`/credit-notes/${id}/html`),
  },
  debtors: {
    ageing: () => request("/debtors/ageing", ageingReportSchema),
    statement: (customerId: string, p: { start?: string; end?: string }) =>
      request(`/customers/${customerId}/statement${qs(p)}`, statementSchema),
    statementHtml: (customerId: string, p: { start?: string; end?: string }) =>
      html(`/customers/${customerId}/statement/html${qs(p)}`),
  },
  ai: {
    status: () =>
      request("/ai/status", z.object({ enabled: z.boolean(), model: z.string(), fast_model: z.string() })),
    list: (status?: "template") => request(`/ai/documents${qs({ status })}`, z.array(aiDocumentItemSchema)),
    get: (id: string) => request(`/ai/documents/${id}`, aiDocumentSchema),
    update: (id: string, v: { title?: string; content_md?: string; status?: "draft" | "final" }) =>
      request(`/ai/documents/${id}`, aiDocumentSchema, { method: "PATCH", body: v }),
    remove: (id: string) => request(`/ai/documents/${id}`, null, { method: "DELETE" }),
    saveAsTemplate: (id: string) => request(`/ai/documents/${id}/template`, aiDocumentSchema, { method: "POST" }),
    useTemplate: (id: string) => request(`/ai/templates/${id}/use`, aiDocumentSchema, { method: "POST" }),
    render: (v: { title: string; content_md: string; customer_id: string | null }) =>
      html("/ai/render", { method: "POST", body: v }),
    quoteFromText: (text: string) =>
      request("/ai/quote-from-text", quoteFromTextSchema, { method: "POST", body: { text } }),
    generate: (payload: GeneratePayload, onDelta: (text: string) => void, signal?: AbortSignal) =>
      streamGenerate(payload, onDelta, signal),
  },
  reports: {
    dashboard: () => request("/reports/dashboard", dashboardSchema),
    list: () => request("/reports/monthly", z.array(monthlyReportItemSchema)),
    get: (period: string) => request(`/reports/monthly/${period}`, monthlyReportSchema),
    generate: (period: string) =>
      request(`/reports/monthly/${period}/generate`, monthlyReportSchema, { method: "POST" }),
    html: (period: string) => html(`/reports/monthly/${period}/html`),
  },
  whatsapp: {
    status: () => request("/whatsapp/status", waConfigSchema),
    conversations: (q?: string) => request(`/whatsapp/conversations${qs({ q })}`, z.array(waConversationSchema)),
    thread: (customerId: string) => request(`/whatsapp/conversations/${customerId}`, waThreadSchema),
    seen: (customerId: string) => request(`/whatsapp/conversations/${customerId}/seen`, null, { method: "POST" }),
    reply: (customerId: string, body: string) =>
      request(`/whatsapp/conversations/${customerId}/messages`, waMessageSchema, { method: "POST", body: { body } }),
    send: (payload: WaSendPayload) => request("/whatsapp/send", waMessageSchema, { method: "POST", body: payload }),
    message: (id: string) => request(`/whatsapp/messages/${id}`, waMessageSchema),
    forDocument: (docType: "invoice" | "quote" | "statement", docId: string) =>
      request(`/whatsapp/messages${qs({ doc_type: docType, doc_id: docId })}`, z.array(waMessageSchema)),
    shareLink: (kind: "invoice" | "quote" | "statement", id: string) =>
      request(`/whatsapp/share/${kind}/${id}`, z.object({ url: z.string() })),
    /** Inbound photo / file: fetched through the API (authenticated), opened as a blob. */
    media: (id: string) => requestRaw(`/whatsapp/messages/${id}/media`).then((r) => r.blob()),
  },
  /** Customer-facing document links (no login: the token is the permission). */
  publicDocument: {
    get: (token: string) => request(`/public/documents/${token}`, publicDocumentSchema, { retry: false }),
    html: (token: string) => html(`/public/documents/${token}/html`, { retry: false }),
    pay: (token: string) =>
      request(`/public/documents/${token}/pay`, payActionSchema, { method: "POST", retry: false }),
  },
  bank: {
    upload: (file: File) => {
      const body = new FormData();
      body.append("file", file);
      return request("/bank/imports", bankImportSchema, { method: "POST", body });
    },
    imports: () => request("/bank/imports", bankImportSchema.array()),
    transactions: (status: BankTxnStatus) => request(`/bank/transactions${qs({ status })}`, bankTxnsSchema),
    match: (id: string, invoiceId: string) =>
      request(`/bank/transactions/${id}/match`, bankTxnSchema, { method: "POST", body: { invoice_id: invoiceId } }),
    matchMany: (items: [string, string][]) =>
      request("/bank/transactions/match", matchManySchema, { method: "POST", body: { items } }),
    unmatch: (id: string) => request(`/bank/transactions/${id}/unmatch`, bankTxnSchema, { method: "POST" }),
    ignore: (id: string) => request(`/bank/transactions/${id}/ignore`, bankTxnSchema, { method: "POST" }),
    restore: (id: string) => request(`/bank/transactions/${id}/restore`, bankTxnSchema, { method: "POST" }),
  },
  deliveries: {
    list: (status: DeliveryFilter, q?: string) =>
      request(`/delivery-notes${qs({ status, q })}`, deliveryListItemSchema.array()),
    get: (id: string) => request(`/delivery-notes/${id}`, deliverySchema),
    file: (id: string, fileId: string) => requestRaw(`/delivery-notes/${id}/files/${fileId}`).then((r) => r.blob()),
    create: (
      invoiceId: string,
      body: { lines: { document_line_id: string; qty: string }[]; deliver_to: string | null; instructions: string | null },
    ) => request(`/invoices/${invoiceId}/delivery-notes`, deliverySchema, { method: "POST", body }),
    dispatch: (id: string) => request(`/delivery-notes/${id}/dispatch`, deliverySchema, { method: "POST" }),
    cancel: (id: string) => request(`/delivery-notes/${id}/cancel`, deliverySchema, { method: "POST" }),
    record: (
      id: string,
      body: { lines: { id: string; qty: string }[]; signed_by: string | null; reason: string | null },
    ) => request(`/delivery-notes/${id}/record`, deliverySchema, { method: "POST", body }),
    resolve: (id: string, outcome: string) =>
      request(`/delivery-notes/${id}/resolve`, deliverySchema, { method: "POST", body: { outcome } }),
    send: (id: string) => request(`/delivery-notes/${id}/send`, waMessageSchema, { method: "POST" }),
    order: (invoiceId: string) => request(`/invoices/${invoiceId}/order`, orderSchema),
    creditShortfall: (invoiceId: string) =>
      request(`/invoices/${invoiceId}/order/credit-shortfall`, creditNoteSchema, { method: "POST" }),
    attention: () => request("/attention", attentionItemSchema.array()),
  },
  refunds: {
    list: (invoiceId: string) => request(`/invoices/${invoiceId}/refunds`, refundsSchema),
    create: (invoiceId: string, body: RefundPayload) =>
      request(`/invoices/${invoiceId}/refunds`, refundSchema, { method: "POST", body }),
    retry: (id: string) => request(`/refunds/${id}/retry`, refundSchema, { method: "POST" }),
    settle: (id: string, done: boolean) =>
      request(`/refunds/${id}/settle`, refundSchema, { method: "POST", body: { done } }),
    evidence: (invoiceId: string) => downloadFile(`/invoices/${invoiceId}/evidence`, "evidence.zip"),
  },
  /** The QR link on a delivery note. No session: the signed token is the permission. */
  publicDeliveries: {
    get: (token: string) => request(`/public/deliveries/${token}`, publicDeliverySchema, { retry: false }),
    sign: (token: string, form: FormData) =>
      request(`/public/deliveries/${token}/sign`, null, { method: "POST", body: form, retry: false }),
  },
  accounting: {
    vat: (start: string, end: string) => request(`/accounting/vat${qs({ start, end })}`, vatSummarySchema),
    exportCsv: (kind: ExportKind, start: string, end: string) =>
      downloadFile(`/accounting/export/${kind}${qs({ start, end })}`, `${kind}.csv`),
  },
  team: {
    get: () => request("/team", teamSchema),
    invite: (email: string, role: InvitableRole) =>
      request("/team/invites", newInviteSchema, { method: "POST", body: { email, role } }),
    newLink: (id: string) => request(`/team/invites/${id}/link`, newInviteSchema, { method: "POST" }),
    revoke: (id: string) => request(`/team/invites/${id}`, null, { method: "DELETE" }),
    changeRole: (userId: string, role: InvitableRole) =>
      request(`/team/members/${userId}`, null, { method: "PATCH", body: { role } }),
    remove: (userId: string) => request(`/team/members/${userId}`, null, { method: "DELETE" }),
  },
  invites: {
    info: (token: string) => request(`/invites/${token}`, inviteInfoSchema),
    accept: (token: string) =>
      request(`/invites/${token}/accept`, z.object({ business_id: z.uuid() }), { method: "POST" }),
  },
  billing: {
    get: () => request("/billing", billingSchema),
    checkout: (plan: PlanId) => request("/billing/checkout", checkoutSchema, { method: "POST", body: { plan } }),
    cancel: () => request("/billing/cancel", billingSchema, { method: "POST" }),
  },
  payments: {
    settings: () => request("/payments/settings", paymentSettingsSchema),
    connectYoco: (secret_key: string) =>
      request("/payments/yoco", paymentSettingsSchema, { method: "POST", body: { secret_key } }),
    connectPayfast: (v: { merchant_id: string; merchant_key: string; passphrase: string | null; sandbox: boolean }) =>
      request("/payments/payfast", paymentSettingsSchema, { method: "POST", body: v }),
    disconnect: (provider: PaymentProvider) =>
      request(`/payments/${provider}`, paymentSettingsSchema, { method: "DELETE" }),
    setPreferred: (provider: PaymentProvider) =>
      request("/payments/preferred", paymentSettingsSchema, { method: "PUT", body: { provider } }),
    links: (invoiceId: string) => request(`/invoices/${invoiceId}/payment-links`, z.array(paymentLinkSchema)),
    attention: () => request("/payments/attention", z.array(paymentLinkSchema)),
    resolve: (linkId: string) => request(`/payments/links/${linkId}/resolve`, paymentLinkSchema, { method: "POST" }),
  },
  reminders: {
    list: (status?: "due" | "sent" | "skipped") =>
      request(`/reminders${qs({ status })}`, z.array(reminderSchema)),
    mark: (id: string, action: "sent" | "skip" | "reopen") =>
      request(`/reminders/${id}/${action}`, reminderSchema, { method: "POST" }),
    rules: () => request("/reminder-rules", z.array(reminderRuleSchema)),
    saveRules: (rules: Omit<ReminderRule, "id">[]) =>
      request("/reminder-rules", z.array(reminderRuleSchema), { method: "PUT", body: { rules } }),
  },
};

export type DocumentListParams = {
  q?: string;
  status?: string;
  customer_id?: string;
  sort?: string;
  limit?: number;
  offset?: number;
};

export type PaymentPayload = {
  amount: string;
  method: PaymentMethod;
  reference: string | null;
  paid_at: string;
};

export type ImportKind = "customers" | "products";

function importCsv(kind: ImportKind, file: File, dryRun: boolean) {
  const form = new FormData();
  form.append("file", file);
  return request(`/${kind}/import?dry_run=${dryRun}`, importResultSchema, { method: "POST", body: form });
}

/** Query string from defined, non-empty params. */
function qs(params: Record<string, string | number | undefined | null>) {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : "";
}

const customerPage = pageSchema(customerSchema);
const productPage = pageSchema(productSchema);

export type CustomerListParams = {
  q?: string;
  tag?: string;
  sort?: "name" | "-name" | "created_at" | "-created_at";
  limit?: number;
  offset?: number;
};
export type ProductListParams = {
  q?: string;
  status?: "active" | "archived" | "all";
  sort?: "name" | "-name" | "unit_price" | "-unit_price" | "-created_at";
  limit?: number;
  offset?: number;
};

export const queryKeys = {
  me: ["me"] as const,
  business: (id: string | null) => ["business", id] as const,
  customers: ["customers"] as const,
  customerList: (p: CustomerListParams) => ["customers", "list", p] as const,
  customer: (id: string) => ["customers", "detail", id] as const,
  customerTags: ["customers", "tags"] as const,
  products: ["products"] as const,
  productList: (p: ProductListParams) => ["products", "list", p] as const,
  quotes: ["quotes"] as const,
  quoteList: (p: DocumentListParams) => ["quotes", "list", p] as const,
  quote: (id: string) => ["quotes", "detail", id] as const,
  invoices: ["invoices"] as const,
  invoiceList: (p: DocumentListParams) => ["invoices", "list", p] as const,
  invoice: (id: string) => ["invoices", "detail", id] as const,
  invoiceSummary: (customerId?: string) => ["invoices", "summary", customerId ?? "all"] as const,
  documentHtml: (kind: DocKind, id: string, updatedAt: string) => [`${kind}s`, "html", id, updatedAt] as const,
  creditNote: (id: string) => ["creditNotes", id] as const,
  ageing: ["debtors", "ageing"] as const,
  statement: (customerId: string, start?: string, end?: string) =>
    ["debtors", "statement", customerId, start, end] as const,
  reminders: (status?: string) => ["reminders", status ?? "all"] as const,
  reminderRules: ["reminders", "rules"] as const,
  dashboard: ["reports", "dashboard"] as const,
  reports: ["reports", "monthly"] as const,
  report: (period: string) => ["reports", "monthly", period] as const,
  aiStatus: ["ai", "status"] as const,
  aiDocs: (status?: string) => ["ai", "documents", status ?? "all"] as const,
  aiDoc: (id: string) => ["ai", "document", id] as const,
  waStatus: ["whatsapp", "status"] as const,
  waConversations: (q?: string) => ["whatsapp", "conversations", q ?? ""] as const,
  waThread: (customerId: string) => ["whatsapp", "thread", customerId] as const,
  waDocument: (docType: string, docId: string) => ["whatsapp", "document", docType, docId] as const,
  publicDocument: (token: string) => ["public", token] as const,
  paymentSettings: ["payments", "settings"] as const,
  paymentLinks: (invoiceId: string) => ["payments", "links", invoiceId] as const,
  billing: ["billing"] as const,
  team: ["team"] as const,
  bank: (status: string) => ["bank", "transactions", status] as const,
  bankImports: ["bank", "imports"] as const,
  vat: (start: string, end: string) => ["accounting", "vat", start, end] as const,
  // Everything that changes when a delivery does shares this prefix.
  deliveries: ["deliveries"] as const,
  deliveryList: (status: string, q: string) => ["deliveries", "list", status, q] as const,
  delivery: (id: string) => ["deliveries", "detail", id] as const,
  deliveryFile: (id: string, fileId: string) => ["delivery-files", id, fileId] as const,
  order: (invoiceId: string) => ["deliveries", "order", invoiceId] as const,
  attention: ["deliveries", "attention"] as const,
  refunds: (invoiceId: string) => ["refunds", invoiceId] as const,
};

export type GenerateDone = { id: string; title: string; customer_name: string | null; truncated: boolean };

/**
 * POST /ai/generate and read its server-sent events. Calls `onDelta` with each chunk of text
 * as Claude writes it; resolves with the saved draft's id when done.
 */
async function streamGenerate(
  payload: GeneratePayload,
  onDelta: (text: string) => void,
  signal?: AbortSignal,
): Promise<GenerateDone> {
  const res = await requestRaw("/ai/generate", { method: "POST", body: payload, signal });
  const reader = res.body?.getReader();
  if (!reader) throw new ApiError(500, "Streaming isn't supported by this browser");
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      const event = /^event: (.+)$/m.exec(block)?.[1];
      const data = /^data: (.+)$/m.exec(block)?.[1];
      if (!event || !data) continue;
      const parsed = JSON.parse(data);
      if (event === "delta") onDelta(parsed.text as string);
      else if (event === "done") return parsed as GenerateDone;
      else if (event === "error") throw new ApiError(502, parsed.message as string);
    }
  }
  throw new ApiError(502, "The connection closed before the document was finished. Try again.");
}
