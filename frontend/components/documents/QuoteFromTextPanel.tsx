"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Lightbulb, Loader2, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatZAR } from "@/lib/format";
import type { SuggestedLine } from "@/lib/schemas";

/**
 * "Describe the job": free text -> suggested line items. Prices only ever come from the
 * business's saved products; anything else is added without a price for the owner to fill in.
 */
export function QuoteFromTextPanel({
  open,
  onOpenChange,
  onAdd,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onAdd: (lines: SuggestedLine[]) => void;
}) {
  const status = useQuery({ queryKey: queryKeys.aiStatus, queryFn: api.ai.status, enabled: open });
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<boolean[]>([]);

  const suggest = useMutation({
    mutationFn: () => api.ai.quoteFromText(text),
    onSuccess: (r) => setPicked(r.lines.map(() => true)),
  });

  useEffect(() => {
    if (!open) {
      setText("");
      setPicked([]);
      suggest.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reset only when the panel closes
  }, [open]);

  const result = suggest.data;
  const chosen = result ? result.lines.filter((_, i) => picked[i]) : [];
  const unpriced = chosen.filter((l) => l.unit_price === null).length;

  return (
    <SlideOver
      open={open}
      onOpenChange={onOpenChange}
      title="Describe the job"
      description="Write it the way you'd explain it to a colleague. You choose what goes on the quote."
      footer={
        result ? (
          <>
            <Button variant="outline" onClick={() => suggest.reset()}>
              Start over
            </Button>
            <Button
              disabled={chosen.length === 0}
              onClick={() => {
                onAdd(chosen);
                onOpenChange(false);
              }}
            >
              Add {chosen.length} line{chosen.length === 1 ? "" : "s"}
            </Button>
          </>
        ) : (
          <Button onClick={() => suggest.mutate()} disabled={text.trim().length < 5 || suggest.isPending || !status.data?.enabled}>
            {suggest.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
            Suggest line items
          </Button>
        )
      }
    >
      {status.data && !status.data.enabled ? (
        <p className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning-text">
          AI isn&apos;t switched on for this server yet (ANTHROPIC_API_KEY).
        </p>
      ) : !result ? (
        <div className="flex flex-col gap-3">
          <Field label="The job" htmlFor="qft-text" hint="Mention quantities, sizes and whether you supply materials.">
            <Textarea
              id="qft-text"
              rows={6}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="e.g. Paint 3 bedrooms and a passage, 2 coats, supply paint. Fix 2 cracks in the lounge ceiling."
              maxLength={4000}
              autoFocus
            />
          </Field>
          {suggest.error && (
            <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
              {suggest.error instanceof ApiError ? suggest.error.userMessage : "Couldn't suggest lines. Try again."}
            </p>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          {result.lines.length === 0 ? (
            <p className="text-sm text-muted">No line items came out of that description. Add a bit more detail and try again.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {result.lines.map((l, i) => (
                <li key={i}>
                  <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3 has-[:checked]:border-primary/50 has-[:checked]:bg-primary-soft/40">
                    <input
                      type="checkbox"
                      checked={picked[i] ?? false}
                      onChange={(e) => setPicked((p) => p.map((v, j) => (j === i ? e.target.checked : v)))}
                      className="mt-1 size-4 accent-[var(--primary-strong)]"
                    />
                    <span className="min-w-0 flex-1 text-sm">
                      <span className="block font-medium">{l.description}</span>
                      <span className="block text-xs text-muted">
                        {l.qty.replace(/\.?0+$/, "")} {l.unit ?? "each"} ·{" "}
                        {l.unit_price !== null ? (
                          <>
                            {formatZAR(l.unit_price)} each <span className="text-success-text">(your saved price)</span>
                          </>
                        ) : (
                          <span className="text-warning-text">no price yet: you&apos;ll add it</span>
                        )}
                      </span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
          {result.assumptions.length > 0 && (
            <div className="rounded-xl bg-surface-muted p-3 text-[13px]">
              <p className="mb-1 flex items-center gap-1.5 font-medium">
                <Lightbulb className="size-4 text-warning" aria-hidden /> Check these assumptions
              </p>
              <ul className="list-disc pl-5 text-foreground-secondary">
                {result.assumptions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
          )}
          {unpriced > 0 && (
            <p className="text-[13px] text-muted">
              {unpriced} line{unpriced === 1 ? "" : "s"} will be added without a price. The quote can&apos;t be saved until you add them.
            </p>
          )}
        </div>
      )}
    </SlideOver>
  );
}
