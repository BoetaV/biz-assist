"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Download,
  FileText,
  Loader2,
  Mail,
  MapPin,
  MessageCircle,
  Pencil,
  Phone,
  Receipt,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { CustomerFormPanel } from "@/components/customers/CustomerFormPanel";
import { StatusBadge } from "@/components/documents/StatusBadge";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, formatPhone, formatZAR, whatsappLink } from "@/lib/format";
import type { Customer } from "@/lib/schemas";

export default function CustomerDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const { business } = useSession();
  const isAdmin = business.role === "owner" || business.role === "admin";
  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [confirmOverride, setConfirmOverride] = useState(false);

  const query = useQuery({ queryKey: queryKeys.customer(id), queryFn: () => api.customers.get(id) });
  const summary = useQuery({ queryKey: queryKeys.invoiceSummary(id), queryFn: () => api.invoices.summary(id) });

  const setOptIn = useMutation({
    mutationFn: (optIn: boolean) => api.customers.update(id, { whatsapp_opt_in: optIn }),
    onSuccess: (c) => {
      qc.setQueryData(queryKeys.customer(id), c);
      void qc.invalidateQueries({ queryKey: queryKeys.customers });
      toast(c.whatsapp_opt_in ? "WhatsApp consent recorded" : "WhatsApp consent removed");
    },
    onError: () => toast("Couldn't update consent", "error"),
  });

  const remove = useMutation({
    mutationFn: () => api.customers.remove(id),
    onSuccess: () => {
      qc.removeQueries({ queryKey: queryKeys.customer(id) });
      void qc.invalidateQueries({ queryKey: queryKeys.customers });
      toast("Customer deleted");
      router.replace("/customers");
    },
    onError: (err) => {
      setDeleteOpen(false);
      toast(err instanceof ApiError ? err.userMessage : "Couldn't delete", "error");
    },
  });

  const exportData = useMutation({
    mutationFn: () => api.customers.exportData(id),
    onSuccess: (data) => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const name = (query.data?.name ?? "customer").replace(/[^\w-]+/g, "-").toLowerCase();
      Object.assign(document.createElement("a"), { href: url, download: `${name}-data.json` }).click();
      URL.revokeObjectURL(url);
    },
    onError: () => toast("Export failed", "error"),
  });

  if (query.isLoading) {
    return (
      <div className="grid place-items-center py-24" role="status">
        <Loader2 className="size-6 animate-spin text-primary" aria-hidden />
        <span className="sr-only">Loading customer…</span>
      </div>
    );
  }
  if (query.error || !query.data) {
    const notFound = query.error instanceof ApiError && query.error.status === 404;
    return (
      <div className="card mx-auto max-w-md p-8 text-center">
        <p className="font-semibold">{notFound ? "Customer not found" : "Couldn't load this customer"}</p>
        <Button asChild variant="outline" className="mt-4">
          <Link href="/customers">Back to customers</Link>
        </Button>
      </div>
    );
  }

  const c: Customer = query.data;

  return (
    <>
      <Link href="/customers" className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> Customers
      </Link>

      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[22px] font-semibold tracking-tight sm:text-2xl">{c.name}</h1>
          <p className="mt-1 text-sm text-foreground-secondary">
            {c.contact_person ? `${c.contact_person} · ` : ""}Customer since {formatDate(c.created_at)}
          </p>
          {c.tags.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Tags">
              {c.tags.map((t) => (
                <li key={t} className="rounded-md bg-primary-soft px-2 py-0.5 text-xs font-medium text-primary-strong">
                  {t}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex w-full gap-2 sm:w-auto">
          {c.phone_whatsapp && (
            <Button asChild variant="outline" className="flex-1 sm:flex-none">
              <a href={whatsappLink(c.phone_whatsapp)} target="_blank" rel="noopener noreferrer">
                <MessageCircle aria-hidden /> WhatsApp
              </a>
            </Button>
          )}
          <Button asChild variant="outline" className="flex-1 sm:flex-none">
            <Link href={`/customers/${c.id}/statement`}>
              <FileText aria-hidden /> Statement
            </Link>
          </Button>
          <Button onClick={() => setEditOpen(true)} className="flex-1 sm:flex-none">
            <Pencil aria-hidden /> Edit
          </Button>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <section aria-label="Account" className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <AccountTile label="Outstanding" value={summary.data ? formatZAR(summary.data.outstanding) : "…"} />
            <AccountTile
              label="Overdue"
              value={summary.data ? formatZAR(summary.data.overdue) : "…"}
              danger={!!summary.data && Number(summary.data.overdue) > 0}
            />
            <AccountTile
              label="Credit limit"
              value={c.credit_limit ? formatZAR(c.credit_limit, { whole: true }) : "None"}
              className="col-span-2 sm:col-span-1"
            />
          </section>

          <CustomerDocuments customerId={c.id} customerName={c.name} />

          {c.notes && (
            <Card>
              <CardHeader title="Notes" description="Only your team sees these" />
              <CardBody>
                <p className="text-sm whitespace-pre-line text-foreground">{c.notes}</p>
              </CardBody>
            </Card>
          )}
        </div>

        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader title="Contact details" />
            <CardBody>
              <dl className="flex flex-col gap-4 text-sm">
                <Detail icon={Phone} label="WhatsApp / mobile">
                  {c.phone_whatsapp ? (
                    <a href={`tel:${c.phone_whatsapp}`} className="money hover:underline">
                      {formatPhone(c.phone_whatsapp)}
                    </a>
                  ) : null}
                </Detail>
                <Detail icon={Mail} label="Email">
                  {c.email ? (
                    <a href={`mailto:${c.email}`} className="break-all hover:underline">
                      {c.email}
                    </a>
                  ) : null}
                </Detail>
                <Detail icon={MapPin} label="Address">
                  {c.address ? <span className="whitespace-pre-line">{c.address}</span> : null}
                </Detail>
                <Detail icon={FileText} label="VAT number">
                  {c.vat_no ? <span className="money">{c.vat_no}</span> : null}
                </Detail>
              </dl>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="WhatsApp consent" description="Required by POPIA before sending reminders" />
            <CardBody>
              <div className="flex items-center justify-between gap-4">
                <label htmlFor="optin" className="text-sm">
                  {c.whatsapp_opted_out_at ? (
                    <>
                      <span className="font-medium text-danger-text">Replied STOP</span>
                      <span className="block text-xs text-muted">
                        on {formatDate(c.whatsapp_opted_out_at)}. Nothing is sent until they reply START.
                      </span>
                    </>
                  ) : c.whatsapp_opt_in ? (
                    <>
                      <span className="font-medium text-success-text">Agreed</span>
                      {c.whatsapp_opt_in_at && (
                        <span className="block text-xs text-muted">since {formatDate(c.whatsapp_opt_in_at)}</span>
                      )}
                    </>
                  ) : (
                    <span className="font-medium text-foreground-secondary">Not given</span>
                  )}
                </label>
                <Switch
                  id="optin"
                  checked={c.whatsapp_opt_in}
                  disabled={setOptIn.isPending || !c.phone_whatsapp}
                  onCheckedChange={(v) => (v && c.whatsapp_opted_out_at ? setConfirmOverride(true) : setOptIn.mutate(v))}
                />
              </div>
              {!c.phone_whatsapp && <p className="mt-2 text-xs text-muted">Add a mobile number first.</p>}
              <ConfirmDialog
                open={confirmOverride}
                onOpenChange={setConfirmOverride}
                tone="primary"
                title={`Has ${c.name} agreed again?`}
                description={`${c.name} replied STOP on WhatsApp. Only record agreement if they've since told you they want messages again, for example in person or by email. This is kept in the audit log.`}
                confirmLabel="Yes, they agreed"
                pending={setOptIn.isPending}
                onConfirm={() => setOptIn.mutate(true, { onSuccess: () => setConfirmOverride(false) })}
              />
            </CardBody>
          </Card>

          {isAdmin && (
            <Card>
              <CardHeader title="Privacy" description="POPIA requests from this customer" />
              <CardBody className="flex flex-col gap-2">
                <Button variant="outline" onClick={() => exportData.mutate()} disabled={exportData.isPending}>
                  {exportData.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Download aria-hidden />}
                  Export their data
                </Button>
                <Button variant="ghost" className="text-danger-text hover:bg-danger-soft hover:text-danger-text" onClick={() => setDeleteOpen(true)}>
                  <Trash2 aria-hidden /> Delete customer
                </Button>
              </CardBody>
            </Card>
          )}
        </div>
      </div>

      <CustomerFormPanel open={editOpen} onOpenChange={setEditOpen} customer={c} />
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={`Delete ${c.name}?`}
        description="Their contact details, notes and consent record are permanently removed. This can't be undone."
        confirmLabel="Delete customer"
        onConfirm={() => remove.mutate()}
        pending={remove.isPending}
      />
    </>
  );
}

function AccountTile({
  label,
  value,
  className,
  danger,
}: {
  label: string;
  value: string;
  className?: string;
  danger?: boolean;
}) {
  return (
    <div className={`card p-4 ${className ?? ""}`}>
      <p className="text-sm text-muted">{label}</p>
      <p className={`money mt-1 text-xl font-semibold ${danger ? "text-danger-text" : ""}`}>{value}</p>
    </div>
  );
}

function CustomerDocuments({ customerId, customerName }: { customerId: string; customerName: string }) {
  const params = { customer_id: customerId, limit: 10 };
  const invoices = useQuery({ queryKey: queryKeys.invoiceList(params), queryFn: () => api.invoices.list(params) });
  const quotes = useQuery({ queryKey: queryKeys.quoteList(params), queryFn: () => api.quotes.list(params) });
  const rows = [
    ...(invoices.data?.items ?? []).map((i) => ({
      key: i.id,
      href: `/invoices/${i.id}`,
      icon: Receipt,
      label: i.number ?? "Draft invoice",
      date: i.issue_date,
      amount: i.status === "void" || i.status === "paid" ? i.total : i.balance,
      status: i.status,
    })),
    ...(quotes.data?.items ?? []).map((x) => ({
      key: x.id,
      href: `/quotes/${x.id}`,
      icon: FileText,
      label: x.number ?? "Draft quote",
      date: x.issue_date,
      amount: x.total,
      status: x.status,
    })),
  ].sort((a, b) => b.date.localeCompare(a.date));
  const loading = invoices.isLoading || quotes.isLoading;

  return (
    <Card>
      <CardHeader
        title="Quotes & invoices"
        action={
          <div className="flex gap-1">
            <Button asChild variant="ghost" size="sm">
              <Link href={`/quotes/new?customer=${customerId}`}>
                <FileText aria-hidden /> Quote
              </Link>
            </Button>
            <Button asChild variant="secondary" size="sm">
              <Link href={`/invoices/new?customer=${customerId}`}>
                <Receipt aria-hidden /> Invoice
              </Link>
            </Button>
          </div>
        }
      />
      {loading ? (
        <CardBody>
          <Loader2 className="mx-auto size-5 animate-spin text-primary" aria-label="Loading" />
        </CardBody>
      ) : rows.length === 0 ? (
        <CardBody className="py-10 text-center">
          <p className="text-sm font-medium">Nothing sent to {customerName} yet</p>
          <p className="mx-auto mt-1 max-w-sm text-sm text-muted">Their quotes, invoices and payments will show here.</p>
        </CardBody>
      ) : (
        <ul className="mt-2 divide-y divide-border px-2 pb-2">
          {rows.map((r) => (
            <li key={r.key}>
              <Link href={r.href} className="flex items-center gap-3 rounded-xl px-3 py-3 hover:bg-surface-muted">
                <r.icon className="size-4 shrink-0 text-muted" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="money block text-sm font-medium">{r.label}</span>
                  <span className="block text-xs text-muted">{formatDate(r.date)}</span>
                </span>
                <span className="flex flex-col items-end gap-1">
                  <span className="money text-sm font-semibold">{formatZAR(r.amount)}</span>
                  <StatusBadge status={r.status} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Detail({
  icon: Icon,
  label,
  children,
}: {
  icon: typeof Phone;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex gap-3">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
      <div className="min-w-0">
        <dt className="text-xs text-muted">{label}</dt>
        <dd className="mt-0.5 text-foreground">{children ?? <span className="text-muted">Not added</span>}</dd>
      </div>
    </div>
  );
}
