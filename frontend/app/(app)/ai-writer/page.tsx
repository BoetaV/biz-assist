"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronRight, Copy, LayoutTemplate, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AiNotSetUp } from "@/components/ai/AiNotSetUp";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { AI_KINDS } from "@/lib/ai";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { AiKind } from "@/lib/schemas";

export default function AiWriterPage() {
  const router = useRouter();
  const toast = useToast();
  const status = useQuery({ queryKey: queryKeys.aiStatus, queryFn: api.ai.status });
  const docs = useQuery({ queryKey: queryKeys.aiDocs(), queryFn: () => api.ai.list() });
  const templates = useQuery({ queryKey: queryKeys.aiDocs("template"), queryFn: () => api.ai.list("template") });
  const useTemplate = useMutation({
    mutationFn: api.ai.useTemplate,
    onSuccess: (d) => router.push(`/ai-writer/${d.id}`),
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't open the template", "error"),
  });

  return (
    <>
      <PageHeader
        title="AI Writer"
        description="Proposals, letters, reminders and quotation responses, written from your business details. You review everything before it's sent."
      />
      {status.data && !status.data.enabled && <AiNotSetUp />}

      <section aria-labelledby="write-heading">
        <h2 id="write-heading" className="mb-3 text-sm font-semibold text-foreground-secondary">
          What do you want to write?
        </h2>
        <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {(Object.keys(AI_KINDS) as AiKind[]).map((kind) => {
            const k = AI_KINDS[kind];
            return (
              <li key={kind}>
                <Link href={`/ai-writer/new?kind=${kind}`} className="card flex h-full items-start gap-3 p-4 transition-colors hover:border-primary/40">
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary-strong">
                    <k.icon className="size-5" aria-hidden />
                  </span>
                  <span className="min-w-0">
                    <span className="block font-semibold">{k.label}</span>
                    <span className="mt-0.5 block text-sm text-muted">{k.blurb}</span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      </section>

      <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Your documents" description="Drafts and finished documents" />
          {docs.data && docs.data.length === 0 ? (
            <CardBody className="flex flex-col items-center py-10 text-center">
              <Sparkles className="size-8 text-primary" aria-hidden />
              <p className="mt-3 text-sm text-muted">Nothing written yet. Pick a document type above to start.</p>
            </CardBody>
          ) : (
            <ul className="mt-2 divide-y divide-border px-2 pb-2">
              {(docs.data ?? []).map((d) => {
                const Icon = AI_KINDS[d.kind].icon;
                return (
                  <li key={d.id}>
                    <Link href={`/ai-writer/${d.id}`} className="flex items-center gap-3 rounded-xl px-3 py-3 hover:bg-surface-muted">
                      <Icon className="size-4 shrink-0 text-muted" aria-hidden />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{d.title}</span>
                        <span className="block text-xs text-muted">
                          {AI_KINDS[d.kind].label} · {formatDate(d.updated_at)}
                        </span>
                      </span>
                      <span
                        className={
                          d.status === "final"
                            ? "rounded-full bg-success-soft px-2 py-0.5 text-xs font-semibold text-success-text"
                            : "rounded-full bg-surface-muted px-2 py-0.5 text-xs font-semibold text-foreground-secondary"
                        }
                      >
                        {d.status === "final" ? "Final" : "Draft"}
                      </span>
                      <ChevronRight className="size-4 text-muted" aria-hidden />
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader title="Templates" description="Your best documents, to reuse or copy the style of" />
          <CardBody>
            {!templates.data?.length ? (
              <p className="flex items-start gap-2 text-sm text-muted">
                <LayoutTemplate className="mt-0.5 size-4 shrink-0" aria-hidden />
                Save a document as a template to reuse it, or to have the AI write new ones in the same style.
              </p>
            ) : (
              <ul className="flex flex-col gap-2">
                {templates.data.map((t) => (
                  <li key={t.id} className="flex items-center gap-2 rounded-xl border border-border p-2.5">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{t.title}</span>
                      <span className="block text-xs text-muted">{AI_KINDS[t.kind].label}</span>
                    </span>
                    <Button size="sm" variant="ghost" onClick={() => useTemplate.mutate(t.id)} aria-label={`Start a new document from ${t.title}`}>
                      <Copy aria-hidden /> Use
                    </Button>
                    <Button asChild size="sm" variant="ghost">
                      <Link href={`/ai-writer/new?kind=${t.kind}&template=${t.id}`} aria-label={`Write a new one in the style of ${t.title}`}>
                        <Sparkles aria-hidden />
                      </Link>
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>
    </>
  );
}
