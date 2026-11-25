"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Loader2, Sparkles, Square } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { AiNotSetUp } from "@/components/ai/AiNotSetUp";
import { CustomerPicker, type PickedCustomer } from "@/components/documents/CustomerPicker";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { AI_KINDS, LANGUAGES, LENGTHS, TONES } from "@/lib/ai";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatZAR } from "@/lib/format";
import { aiKindSchema, type AiKind, type GeneratePayload } from "@/lib/schemas";
import { cn } from "@/lib/utils";

export default function NewAiDocumentPage() {
  return (
    <Suspense>
      <NewAiDocument />
    </Suspense>
  );
}

function Chips<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => (
          <label
            key={o.value}
            className={cn(
              "inline-flex h-9 cursor-pointer items-center rounded-xl border px-3 text-sm font-medium has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-primary",
              value === o.value ? "border-primary-strong bg-primary-soft text-primary-strong" : "border-border bg-surface text-foreground-secondary",
            )}
          >
            <input type="radio" className="sr-only" checked={value === o.value} onChange={() => onChange(o.value)} />
            {o.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function NewAiDocument() {
  const params = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const status = useQuery({ queryKey: queryKeys.aiStatus, queryFn: api.ai.status });
  const initialKind = aiKindSchema.safeParse(params.get("kind")).data ?? "proposal";

  const [kind, setKind] = useState<AiKind>(initialKind);
  const [customer, setCustomer] = useState<PickedCustomer | null>(null);
  const [linkId, setLinkId] = useState<string>(params.get("quote") ?? params.get("invoice") ?? "");
  const [templateId, setTemplateId] = useState<string>(params.get("template") ?? "");
  const [brief, setBrief] = useState("");
  const [tone, setTone] = useState<GeneratePayload["tone"]>(initialKind === "payment_reminder" ? "friendly" : "professional");
  const [length, setLength] = useState<GeneratePayload["length"]>("standard");
  const [language, setLanguage] = useState<GeneratePayload["language"]>("en");
  const [channel, setChannel] = useState<GeneratePayload["channel"]>("whatsapp");
  const [output, setOutput] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const outRef = useRef<HTMLDivElement>(null);

  const meta = AI_KINDS[kind];
  const preCustomer = params.get("customer");

  // Pre-select a customer passed in the URL (e.g. from an invoice's "Write a reminder").
  const preloaded = useQuery({
    queryKey: queryKeys.customer(preCustomer ?? ""),
    queryFn: () => api.customers.get(preCustomer!),
    enabled: !!preCustomer,
  });
  useEffect(() => {
    if (preloaded.data && !customer) setCustomer(preloaded.data);
  }, [preloaded.data, customer]);

  const docParams = { customer_id: customer?.id, limit: 20 };
  const quotes = useQuery({
    queryKey: queryKeys.quoteList(docParams),
    queryFn: () => api.quotes.list(docParams),
    enabled: !!customer && meta.link === "quote",
  });
  const invoices = useQuery({
    queryKey: queryKeys.invoiceList({ ...docParams, status: "unpaid" }),
    queryFn: () => api.invoices.list({ ...docParams, status: "unpaid" }),
    enabled: !!customer && meta.link === "invoice",
  });
  const templates = useQuery({ queryKey: queryKeys.aiDocs("template"), queryFn: () => api.ai.list("template") });

  useEffect(() => {
    outRef.current?.scrollTo({ top: outRef.current.scrollHeight });
  }, [output]);

  const needsInvoice = kind === "payment_reminder" && !linkId;
  const canGenerate = status.data?.enabled && !running && !needsInvoice;

  const generate = async () => {
    setOutput("");
    setError(null);
    setRunning(true);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const done = await api.ai.generate(
        {
          kind,
          customer_id: customer?.id ?? null,
          quote_id: meta.link === "quote" && linkId ? linkId : null,
          invoice_id: meta.link === "invoice" && linkId ? linkId : null,
          template_id: templateId || null,
          brief,
          tone,
          language,
          length,
          channel,
        },
        (text) => setOutput((o) => o + text),
        controller.signal,
      );
      toast(done.truncated ? "Draft saved, but it was cut short. Check the ending." : "Draft saved. Review it before sending.");
      router.push(`/ai-writer/${done.id}`);
    } catch (e) {
      if (controller.signal.aborted) setError("Stopped. Nothing was saved.");
      else if (e instanceof ApiError && e.isPlanLimit) {
        setError(e.userMessage);
        toast(e.userMessage, "error", { label: "See plans", href: "/settings/billing" });
      } else setError(e instanceof ApiError ? e.userMessage : "Something went wrong. Try again.");
      setRunning(false);
    }
  };

  const linkOptions =
    meta.link === "quote"
      ? (quotes.data?.items ?? []).map((q) => ({ id: q.id, label: `${q.number ?? "Draft quote"} · ${formatZAR(q.total)}` }))
      : meta.link === "invoice"
        ? (invoices.data?.items ?? []).map((i) => ({ id: i.id, label: `${i.number} · ${formatZAR(i.balance)} owed${i.days_overdue ? ` · ${i.days_overdue} days late` : ""}` }))
        : [];

  return (
    <>
      <Link href="/ai-writer" className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> AI Writer
      </Link>
      <h1 className="mb-5 text-[22px] font-semibold tracking-tight sm:text-2xl">Write with AI</h1>
      {status.data && !status.data.enabled && <AiNotSetUp />}

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] xl:items-start">
        <Card>
          <CardBody className="flex flex-col gap-5">
            <Field label="Document" htmlFor="ai-kind">
              <select
                id="ai-kind"
                value={kind}
                onChange={(e) => {
                  setKind(e.target.value as AiKind);
                  setLinkId("");
                }}
                className="h-11 rounded-xl border border-border bg-surface px-3 text-[15px] sm:h-10 sm:text-sm"
              >
                {(Object.keys(AI_KINDS) as AiKind[]).map((k) => (
                  <option key={k} value={k}>
                    {AI_KINDS[k].label}
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Customer" htmlFor="ai-customer" optional={kind !== "payment_reminder"}>
              <CustomerPicker
                value={customer}
                onChange={(c) => {
                  setCustomer(c);
                  setLinkId("");
                }}
              />
            </Field>

            {meta.link && customer && (
              <Field
                label={meta.link === "quote" ? "Based on quote" : "Invoice"}
                htmlFor="ai-link"
                optional={meta.link === "quote"}
                hint={linkOptions.length === 0 ? `No ${meta.link === "quote" ? "quotes" : "unpaid invoices"} for this customer.` : undefined}
              >
                <select
                  id="ai-link"
                  value={linkId}
                  onChange={(e) => setLinkId(e.target.value)}
                  className="h-11 rounded-xl border border-border bg-surface px-3 text-[15px] sm:h-10 sm:text-sm"
                >
                  <option value="">{meta.link === "quote" ? "None" : "Choose an invoice"}</option>
                  {linkOptions.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </Field>
            )}

            <Field label="Your notes" htmlFor="ai-brief" optional={kind === "payment_reminder"} hint="The AI only uses facts you give it. Anything missing becomes a [placeholder] for you to fill in.">
              <Textarea id="ai-brief" rows={6} value={brief} onChange={(e) => setBrief(e.target.value)} placeholder={meta.placeholder} maxLength={6000} />
            </Field>

            <Chips label="Tone" options={TONES} value={tone} onChange={setTone} />
            {kind === "payment_reminder" ? (
              <Chips label="For" options={[{ value: "whatsapp", label: "WhatsApp" }, { value: "email", label: "Email" }] as const} value={channel} onChange={setChannel} />
            ) : (
              <Chips label="Length" options={LENGTHS} value={length} onChange={setLength} />
            )}
            <Chips label="Language" options={LANGUAGES} value={language} onChange={setLanguage} />

            {!!templates.data?.length && (
              <Field label="Write it in the style of" htmlFor="ai-template" optional>
                <select
                  id="ai-template"
                  value={templateId}
                  onChange={(e) => setTemplateId(e.target.value)}
                  className="h-11 rounded-xl border border-border bg-surface px-3 text-[15px] sm:h-10 sm:text-sm"
                >
                  <option value="">No template</option>
                  {templates.data.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>
                  ))}
                </select>
              </Field>
            )}

            <div className="flex gap-2">
              <Button size="lg" onClick={() => void generate()} disabled={!canGenerate} className="flex-1 sm:flex-none">
                {running ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
                {running ? "Writing…" : `Write ${meta.label.toLowerCase()}`}
              </Button>
              {running && (
                <Button size="lg" variant="outline" onClick={() => abortRef.current?.abort()}>
                  <Square aria-hidden /> Stop
                </Button>
              )}
            </div>
            {needsInvoice && <p className="-mt-3 text-[13px] text-muted">Choose a customer and the invoice to remind them about.</p>}
          </CardBody>
        </Card>

        <Card className="xl:sticky xl:top-20">
          <CardHeader title="Draft" description="Appears here as it's written. You can edit it next." />
          <CardBody>
            <div
              ref={outRef}
              aria-live="polite"
              aria-busy={running}
              className="max-h-[60vh] min-h-48 overflow-y-auto rounded-xl bg-surface-muted p-4 text-[15px] leading-relaxed whitespace-pre-wrap"
            >
              {output || (
                <span className="text-muted">{running ? "Thinking…" : "Fill in the details and press Write."}</span>
              )}
              {running && output && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-primary align-middle" aria-hidden />}
            </div>
            {error && (
              <p role="alert" className="mt-3 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
                {error}
              </p>
            )}
          </CardBody>
        </Card>
      </div>
    </>
  );
}
