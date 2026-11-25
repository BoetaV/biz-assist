"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Eye, Loader2, PencilLine, Send, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys, type DocKind } from "@/lib/api";
import { formatZAR, parseMoneyInput } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import {
  documentFormSchema,
  toDocumentPayload,
  type DocumentFormValues,
  type Invoice,
  type Quote,
  type SuggestedLine,
} from "@/lib/schemas";
import { calculateTotals } from "@/lib/totals";
import { cn } from "@/lib/utils";
import { CustomerPicker, type PickedCustomer } from "./CustomerPicker";
import { DocumentPreviewFrame } from "./DocumentPreviewFrame";
import { LineItemEditor, newLine } from "./LineItemEditor";
import { QuoteFromTextPanel } from "./QuoteFromTextPanel";

const LABELS = {
  quote: { noun: "quote", Noun: "Quote", endDate: "Valid until", list: "/quotes", sendLabel: "Save & mark as sent" },
  invoice: { noun: "invoice", Noun: "Invoice", endDate: "Due date", list: "/invoices", sendLabel: "Save & mark as sent" },
} as const;

function isoToday(): string {
  // Johannesburg date, as the API uses.
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Johannesburg" }).format(new Date());
}

function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/**
 * Create or edit a draft quote/invoice. Form on the left, live preview (the real PDF layout,
 * rendered by the server) on the right; on phones the two are tabs.
 */
export function DocumentEditor({
  kind,
  doc,
  initialCustomer,
  initialValues,
}: {
  kind: DocKind;
  doc?: Quote | Invoice;
  initialCustomer?: PickedCustomer | null;
  initialValues: DocumentFormValues;
}) {
  const L = LABELS[kind];
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const { business } = useSession();
  const [tab, setTab] = useState<"edit" | "preview">("edit");
  const [customer, setCustomer] = useState<PickedCustomer | null>(initialCustomer ?? null);
  const [serverError, setServerError] = useState<string | null>(null);

  const form = useForm<DocumentFormValues>({
    resolver: zodResolver(documentFormSchema),
    defaultValues: initialValues,
    mode: "onTouched",
  });
  const { register, control, handleSubmit, setValue, formState } = form;
  const errors = formState.errors;
  const values = useWatch({ control }) as DocumentFormValues;
  const [describeOpen, setDescribeOpen] = useState(false);

  const addSuggested = (suggested: SuggestedLine[]) => {
    // Replace untouched blank lines (the editor starts with one) rather than leaving them.
    const current = form.getValues("lines").filter((l) => l.description.trim() || l.unit_price.trim());
    const added = suggested.map((l) => ({
      ...newLine(),
      product_id: l.product_id,
      description: l.description,
      qty: l.qty.replace(/\.?0+$/, "").replace(".", ","),
      unit: l.unit && l.unit !== "each" ? l.unit : "",
      unit_price: l.unit_price ? l.unit_price.replace(".", ",") : "",
      vat_applicable: l.vat_applicable,
    }));
    form.setValue("lines", [...current, ...added], { shouldDirty: true });
    toast(`${added.length} line${added.length === 1 ? "" : "s"} added. Check quantities and fill in any missing prices.`);
  };

  // Instant totals (client mirror of the server maths).
  const totals = useMemo(
    () =>
      calculateTotals(
        (values.lines ?? []).map((l) => ({
          qty: l.qty ?? "0",
          unitPrice: parseMoneyInput(l.unit_price ?? "") ?? "0",
          discountPct: l.discount_pct ?? "",
          vatRate: business.vat_registered && l.vat_applicable ? 15 : 0,
        })),
      ),
    [values.lines, business.vat_registered],
  );

  // Live preview: debounced, only from content that parses.
  const previewPayload = useMemo(() => {
    const parsed = documentFormSchema.safeParse(values);
    if (!values.customer_id) return null;
    const usable: DocumentFormValues = parsed.success
      ? parsed.data
      : {
          ...values,
          lines: (values.lines ?? []).filter((l) => lineFormOk(l)),
        };
    return JSON.stringify(toDocumentPayload(kind, usable));
  }, [values, kind]);
  const debouncedPayload = useDebounced(previewPayload, 450);
  const preview = useQuery({
    queryKey: [`${kind}s`, "preview", debouncedPayload],
    queryFn: () => api[`${kind}s`].preview(JSON.parse(debouncedPayload!)),
    enabled: debouncedPayload !== null,
    placeholderData: (prev) => prev,
    staleTime: Infinity,
    retry: false,
  });

  const save = useMutation({
    mutationFn: async ({ v, send }: { v: DocumentFormValues; send: boolean }) => {
      const payload = toDocumentPayload(kind, v);
      const endpoint = api[`${kind}s`];
      const saved = doc ? await endpoint.update(doc.id, payload) : await endpoint.create(payload);
      if (!send) return saved;
      try {
        return await endpoint.send(saved.id);
      } catch (err) {
        throw new SendFailedError(saved.id, err);
      }
    },
    onSuccess: (saved, { send }) => {
      void qc.invalidateQueries({ queryKey: [`${kind}s`] });
      void qc.invalidateQueries({ queryKey: queryKeys.customers });
      toast(send ? `${L.Noun} ${saved.number} is ready to send` : "Draft saved");
      router.replace(`${L.list}/${saved.id}`);
    },
    onError: (err) => {
      const cause = err instanceof SendFailedError ? err.cause : err;
      const message = cause instanceof ApiError ? cause.userMessage : "Couldn't save. Check your connection.";
      setServerError(message);
      if (err instanceof SendFailedError) {
        // The draft did save; only sending was refused. Carry on editing that draft so a
        // retry updates it instead of creating a duplicate.
        void qc.invalidateQueries({ queryKey: [`${kind}s`] });
        if (!doc) {
          toast(`Draft saved, but not sent: ${message}`, "error");
          router.replace(`${L.list}/${err.id}/edit`);
        }
      }
    },
  });

  const submit = (send: boolean) =>
    handleSubmit(
      (v) => {
        if (send && v.lines.length === 0) {
          setServerError("Add at least one line before sending.");
          return;
        }
        setServerError(null);
        save.mutate({ v, send });
      },
      () => setTab("edit"),
    );

  const issueDate = values.issue_date;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <Link
            href={doc ? `${L.list}/${doc.id}` : L.list}
            className="mb-1 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground"
          >
            <ArrowLeft className="size-4" aria-hidden /> {doc ? "Back" : `${L.Noun}s`}
          </Link>
          <h1 className="text-[22px] font-semibold tracking-tight sm:text-2xl">
            {doc ? `Edit draft ${L.noun}` : `New ${L.noun}`}
          </h1>
        </div>
        {/* Phone: switch between form and preview */}
        <div role="tablist" aria-label="View" className="inline-flex rounded-xl border border-border bg-surface p-1 xl:hidden">
          {(["edit", "preview"] as const).map((t) => (
            <button
              key={t}
              role="tab"
              type="button"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={cn(
                "inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-sm font-medium",
                tab === t ? "bg-primary-soft text-primary-strong" : "text-foreground-secondary",
              )}
            >
              {t === "edit" ? <PencilLine className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
              {t === "edit" ? "Edit" : "Preview"}
            </button>
          ))}
        </div>
      </div>

      <QuoteFromTextPanel open={describeOpen} onOpenChange={setDescribeOpen} onAdd={addSuggested} />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,0.85fr)] xl:items-start">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void submit(false)();
          }}
          className={cn("flex flex-col gap-4", tab !== "edit" && "hidden xl:flex")}
          noValidate
        >
          <Card>
            <CardHeader title="Customer & dates" />
            <CardBody className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <Field label="Customer" htmlFor="customer" error={errors.customer_id?.message}>
                  <CustomerPicker
                    value={customer}
                    onChange={(c) => {
                      setCustomer(c);
                      setValue("customer_id", c.id, { shouldValidate: true, shouldDirty: true });
                    }}
                    invalid={!!errors.customer_id}
                    describedBy="customer-msg"
                    warnNoAddress={kind === "invoice" && business.vat_registered && Number(totals.total) > 5000}
                  />
                </Field>
              </div>
              <Field label={kind === "quote" ? "Quote date" : "Invoice date"} htmlFor="issue_date" error={errors.issue_date?.message}>
                <Input
                  id="issue_date"
                  type="date"
                  {...register("issue_date", {
                    onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
                      // Keep the gap (terms / validity) when the issue date moves.
                      if (e.target.value && !formState.dirtyFields.end_date) {
                        const days = kind === "quote" ? 30 : business.payment_terms_days;
                        setValue("end_date", addDays(e.target.value, days));
                      }
                    },
                  })}
                />
              </Field>
              <Field
                label={L.endDate}
                htmlFor="end_date"
                error={errors.end_date?.message}
                hint={kind === "invoice" ? `Your terms: ${business.payment_terms_days} days` : undefined}
              >
                <Input id="end_date" type="date" min={issueDate} {...register("end_date")} />
              </Field>
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Items"
              description={business.vat_registered ? "Prices exclude VAT. VAT (15%) is added per line." : undefined}
              action={
                <Button type="button" variant="secondary" size="sm" onClick={() => setDescribeOpen(true)}>
                  <Sparkles aria-hidden /> Describe the job
                </Button>
              }
            />
            <CardBody>
              <LineItemEditor
                control={control}
                register={register}
                setValue={setValue}
                errors={errors}
                vatRegistered={business.vat_registered}
              />

              <dl className="mt-5 ml-auto flex max-w-xs flex-col gap-1.5 border-t border-border pt-4 text-sm">
                <div className="flex justify-between">
                  <dt className="text-muted">Subtotal{business.vat_registered ? " excl. VAT" : ""}</dt>
                  <dd className="money">{formatZAR(totals.subtotal)}</dd>
                </div>
                {business.vat_registered && (
                  <div className="flex justify-between">
                    <dt className="text-muted">VAT 15%</dt>
                    <dd className="money">{formatZAR(totals.vatTotal)}</dd>
                  </div>
                )}
                <div className="mt-1 flex justify-between border-t border-border pt-2 text-base font-semibold">
                  <dt>Total</dt>
                  <dd className="money">{formatZAR(totals.total)}</dd>
                </div>
              </dl>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Notes & terms" description="Printed at the bottom of the document" />
            <CardBody className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
              <Field label="Notes" htmlFor="notes" optional error={errors.notes?.message}>
                <Textarea id="notes" rows={3} {...register("notes")} placeholder="Thank you for your business!" />
              </Field>
              <Field label="Terms" htmlFor="terms" optional error={errors.terms?.message}>
                <Textarea
                  id="terms"
                  rows={3}
                  {...register("terms")}
                  placeholder={kind === "quote" ? "50% deposit on acceptance, balance on completion." : "Payment by EFT. Use the invoice number as reference."}
                />
              </Field>
            </CardBody>
          </Card>

          {serverError && (
            <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
              {serverError}
            </p>
          )}

          {/* Thumb-reach action bar on phones, inline on desktop */}
          <div className="sticky bottom-20 z-10 -mx-1 flex gap-2 rounded-2xl border border-border bg-surface/95 p-2 shadow-overlay backdrop-blur md:bottom-4 xl:static xl:mx-0 xl:justify-end xl:border-0 xl:bg-transparent xl:p-0 xl:shadow-none">
            <Button type="submit" variant="outline" className="flex-1 xl:flex-none" disabled={save.isPending}>
              {save.isPending && !save.variables?.send && <Loader2 className="animate-spin" aria-hidden />}
              Save draft
            </Button>
            <Button type="button" className="flex-1 xl:flex-none" disabled={save.isPending} onClick={() => void submit(true)()}>
              {save.isPending && save.variables?.send ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
              {L.sendLabel}
            </Button>
          </div>
          <p className="text-xs text-foreground-secondary xl:text-right">
            Marking as sent gives it its number ({kind === "quote" ? business.quote_prefix : business.invoice_prefix}-…) and locks it.
            Sending on WhatsApp and email arrives in milestone 7; until then, download the PDF.
          </p>
        </form>

        <section
          aria-label="Preview"
          className={cn("xl:sticky xl:top-20", tab !== "preview" && "hidden xl:block")}
        >
          {values.customer_id ? (
            <DocumentPreviewFrame html={preview.data} loading={preview.isFetching} title={`${L.Noun} preview`} />
          ) : (
            <div className="card grid aspect-[210/297] place-items-center p-8 text-center text-sm text-muted">
              Choose a customer to see the {L.noun} as they&apos;ll receive it.
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

class SendFailedError extends Error {
  constructor(
    public id: string,
    public cause: unknown,
  ) {
    super("Saved, but sending failed");
  }
}

function lineFormOk(l: Partial<DocumentFormValues["lines"][number]>): boolean {
  return Boolean(
    l.description?.trim() &&
      l.qty &&
      /^\d+([.,]\d{1,3})?$/.test(l.qty.trim()) &&
      Number(l.qty.replace(",", ".")) > 0 &&
      parseMoneyInput(l.unit_price ?? "") !== null,
  );
}

export function defaultValues(kind: DocKind, paymentTermsDays: number, customerId = ""): DocumentFormValues {
  const today = isoToday();
  return {
    customer_id: customerId,
    issue_date: today,
    end_date: addDays(today, kind === "quote" ? 30 : paymentTermsDays),
    lines: [newLine()],
    notes: "",
    terms: "",
  };
}
