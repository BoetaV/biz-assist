"use client";

import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  ClipboardCopy,
  Download,
  FileText,
  LayoutTemplate,
  Loader2,
  MessageCircle,
  MoreHorizontal,
  Sparkles,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { DocumentPreviewFrame } from "@/components/documents/DocumentPreviewFrame";
import { LoadError, Loading } from "@/components/documents/DocumentPages";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Input, Textarea } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { AI_KINDS } from "@/lib/ai";
import { ApiError, api, openPdfPath, queryKeys } from "@/lib/api";
import { whatsappMessageLink } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { AiDocument } from "@/lib/schemas";

/** Markdown -> readable plain text for WhatsApp / clipboard (keeps lists, drops markup). */
function plainText(md: string) {
  return md
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/(^|\s)\*(.+?)\*/g, "$1$2")
    .replace(/^\s*[-*]\s+/gm, "• ")
    .trim();
}

export default function AiDocumentPage() {
  const { id } = useParams<{ id: string }>();
  const query = useQuery({ queryKey: queryKeys.aiDoc(id), queryFn: () => api.ai.get(id) });
  if (query.isLoading) return <Loading label="Loading document…" />;
  if (query.error || !query.data) return <LoadError error={query.error} back="/ai-writer" noun="Document" />;
  return <Editor key={query.data.id} doc={query.data} />;
}

function Editor({ doc }: { doc: AiDocument }) {
  const qc = useQueryClient();
  const toast = useToast();
  const router = useRouter();
  const [title, setTitle] = useState(doc.title);
  const [content, setContent] = useState(doc.content_md);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const dirty = title !== doc.title || content !== doc.content_md;
  const preview = useDebounced({ title, content }, 500);
  const isTemplate = doc.status === "template";

  // Warn before leaving with unsaved edits.
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  const html = useQuery({
    queryKey: ["ai", "render", doc.id, preview.title, preview.content],
    queryFn: () => api.ai.render({ title: preview.title, content_md: preview.content, customer_id: doc.customer_id }),
    placeholderData: (p) => p,
    staleTime: Infinity,
  });

  const refresh = (d: AiDocument) => {
    qc.setQueryData(queryKeys.aiDoc(d.id), d);
    void qc.invalidateQueries({ queryKey: ["ai", "documents"] });
  };
  const err = (e: unknown) => toast(e instanceof ApiError ? e.userMessage : "Something went wrong", "error");

  const save = useMutation({
    mutationFn: (status?: "final") => api.ai.update(doc.id, { title, content_md: content, ...(status ? { status } : {}) }),
    onSuccess: (d, status) => {
      refresh(d);
      toast(status === "final" ? "Marked as final" : "Saved");
    },
    onError: err,
  });
  const template = useMutation({
    mutationFn: async () => {
      if (dirty) await api.ai.update(doc.id, { title, content_md: content });
      return api.ai.saveAsTemplate(doc.id);
    },
    onSuccess: (t) => {
      void qc.invalidateQueries({ queryKey: ["ai", "documents"] });
      toast(`Saved as template "${t.title}"`);
    },
    onError: err,
  });
  const remove = useMutation({
    mutationFn: () => api.ai.remove(doc.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["ai", "documents"] });
      toast("Deleted");
      router.replace("/ai-writer");
    },
    onError: err,
  });

  const download = async (format: "pdf" | "docx") => {
    if (dirty) await save.mutateAsync(undefined);
    if (format === "pdf") {
      await openPdfPath(`/ai/documents/${doc.id}/pdf`, "download", doc.title).catch(err);
      return;
    }
    // Word: same authenticated download path as the PDF helper.
    await openPdfPath(`/ai/documents/${doc.id}/docx`, "download", doc.title).catch(err);
  };

  const copy = async () => {
    await navigator.clipboard.writeText(plainText(content));
    toast("Copied as plain text");
  };

  const meta = AI_KINDS[doc.kind];

  return (
    <>
      <Link href="/ai-writer" className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden /> AI Writer
      </Link>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1">
          <label htmlFor="doc-title" className="sr-only">
            Title
          </label>
          <Input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} className="h-12 text-lg font-semibold sm:h-12 sm:text-lg" maxLength={200} />
          <p className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-muted">
            <meta.icon className="size-3.5" aria-hidden /> {meta.label}
            {doc.customer_name && <span>· {doc.customer_name}</span>}
            <span>· {isTemplate ? "Template" : doc.status === "final" ? "Final" : "Draft: review before sending"}</span>
            {doc.model && (
              <span className="inline-flex items-center gap-1">
                · <Sparkles className="size-3" aria-hidden /> AI-written
              </span>
            )}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => save.mutate(undefined)} disabled={!dirty || save.isPending}>
            {save.isPending && !save.variables ? <Loader2 className="animate-spin" aria-hidden /> : null}
            {dirty ? "Save" : "Saved"}
          </Button>
          {!isTemplate && doc.status !== "final" && (
            <Button onClick={() => save.mutate("final")} disabled={save.isPending}>
              <Check aria-hidden /> Mark as final
            </Button>
          )}
          <Button variant="outline" onClick={() => void download("pdf")}>
            <Download aria-hidden /> PDF
          </Button>
          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <Button variant="ghost" size="icon" aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </DropdownMenu.Trigger>
            <DropdownMenu.Portal>
              <DropdownMenu.Content align="end" sideOffset={6} className="z-50 min-w-52 rounded-[14px] border border-border bg-surface p-1.5 shadow-overlay">
                {[
                  { label: "Download Word (.docx)", icon: FileText, on: () => void download("docx") },
                  { label: "Copy text", icon: ClipboardCopy, on: () => void copy() },
                  {
                    label: "Send on WhatsApp",
                    icon: MessageCircle,
                    on: () => window.open(whatsappMessageLink(null, plainText(content)), "_blank", "noopener"),
                  },
                  ...(!isTemplate ? [{ label: "Save as template", icon: LayoutTemplate, on: () => template.mutate() }] : []),
                  { label: "Delete", icon: Trash2, on: () => setDeleteOpen(true), danger: true },
                ].map((item) => (
                  <DropdownMenu.Item
                    key={item.label}
                    onSelect={item.on}
                    className={`flex h-10 cursor-pointer items-center gap-2.5 rounded-lg px-3 text-sm outline-none data-[highlighted]:bg-surface-muted ${"danger" in item ? "text-danger-text" : "text-foreground-secondary"}`}
                  >
                    <item.icon className="size-4" aria-hidden />
                    {item.label}
                  </DropdownMenu.Item>
                ))}
              </DropdownMenu.Content>
            </DropdownMenu.Portal>
          </DropdownMenu.Root>
        </div>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-2 xl:items-start">
        <div className="flex flex-col gap-2">
          <label htmlFor="doc-content" className="text-sm font-medium">
            Text
          </label>
          <Textarea
            id="doc-content"
            value={content}
            onChange={(e) => setContent(e.target.value)}
            className="min-h-[60vh] font-mono text-[13px] leading-relaxed sm:text-[13px]"
            spellCheck
          />
          <p className="text-xs text-muted">
            Formatting: <code># Heading</code>, <code>**bold**</code>, <code>- list item</code>. Check every fact and fill in any
            [placeholders] before sending.
          </p>
        </div>
        <DocumentPreviewFrame html={html.data} loading={html.isFetching} title="Document preview" className="xl:sticky xl:top-20" />
      </div>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={`Delete "${doc.title}"?`}
        description="This can't be undone."
        confirmLabel="Delete"
        onConfirm={() => remove.mutate()}
        pending={remove.isPending}
      />
    </>
  );
}
