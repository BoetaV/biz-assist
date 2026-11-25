"use client";

import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { ApiError, api, queryKeys, type DocKind } from "@/lib/api";
import { toDocumentForm, type Invoice, type Quote } from "@/lib/schemas";
import { DocumentEditor, defaultValues } from "./DocumentEditor";

export function Loading({ label }: { label: string }) {
  return (
    <div className="grid place-items-center py-24" role="status">
      <Loader2 className="size-6 animate-spin text-primary" aria-hidden />
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function LoadError({ error, back, noun }: { error: unknown; back: string; noun: string }) {
  const notFound = error instanceof ApiError && error.status === 404;
  return (
    <div className="card mx-auto max-w-md p-8 text-center">
      <p className="font-semibold">{notFound ? `${noun} not found` : `Couldn't load this ${noun.toLowerCase()}`}</p>
      <Button asChild variant="outline" className="mt-4">
        <Link href={back}>Back</Link>
      </Button>
    </div>
  );
}

/** /quotes/new and /invoices/new. `?customer=<id>` pre-selects the customer. */
export function NewDocumentPage({ kind }: { kind: DocKind }) {
  const { business } = useSession();
  const customerId = useSearchParams().get("customer");
  const customer = useQuery({
    queryKey: queryKeys.customer(customerId ?? ""),
    queryFn: () => api.customers.get(customerId!),
    enabled: !!customerId,
  });

  if (customerId && customer.isLoading) return <Loading label="Loading…" />;
  const c = customer.data;
  return (
    <DocumentEditor
      kind={kind}
      initialCustomer={c ?? null}
      initialValues={defaultValues(kind, business.payment_terms_days, c?.id ?? "")}
    />
  );
}

/** /quotes/[id]/edit and /invoices/[id]/edit: drafts only. */
export function EditDocumentPage({ kind }: { kind: DocKind }) {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const list = `/${kind}s`;
  const query = useQuery<Quote | Invoice>({
    queryKey: kind === "quote" ? queryKeys.quote(id) : queryKeys.invoice(id),
    queryFn: (): Promise<Quote | Invoice> => (kind === "quote" ? api.quotes.get(id) : api.invoices.get(id)),
  });
  const doc = query.data;
  const locked = doc && doc.status !== "draft";

  useEffect(() => {
    if (locked) router.replace(`${list}/${id}`);
  }, [locked, router, list, id]);

  if (query.isLoading || locked) return <Loading label="Loading…" />;
  if (query.error || !doc) return <LoadError error={query.error} back={list} noun={kind === "quote" ? "Quote" : "Invoice"} />;
  return <DocumentEditor kind={kind} doc={doc} initialCustomer={doc.customer} initialValues={toDocumentForm(doc, kind)} />;
}
