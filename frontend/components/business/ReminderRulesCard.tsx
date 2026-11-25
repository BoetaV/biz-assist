"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import type { ReminderRule, ReminderTone } from "@/lib/schemas";

type Draft = Omit<ReminderRule, "id"> & { key: string };

const TONES: { value: ReminderTone; label: string }[] = [
  { value: "friendly", label: "Friendly" },
  { value: "firm", label: "Firm" },
  { value: "final", label: "Final notice" },
];

function describe(days: number) {
  if (days < 0) return `${-days} day${days === -1 ? "" : "s"} before the due date`;
  if (days === 0) return "On the due date";
  return `${days} day${days === 1 ? "" : "s"} after the due date`;
}

export function ReminderRulesCard({ canEdit }: { canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const rules = useQuery({ queryKey: queryKeys.reminderRules, queryFn: api.reminders.rules });
  const [draft, setDraft] = useState<Draft[]>([]);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (rules.data && !dirty) {
      setDraft(rules.data.map(({ id, ...r }) => ({ ...r, key: id })));
    }
  }, [rules.data, dirty]);

  const update = (key: string, patch: Partial<Draft>) => {
    setDirty(true);
    setDraft((d) => d.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  };

  const offsets = draft.map((r) => r.days_offset);
  const duplicate = offsets.length !== new Set(offsets).size;

  const save = useMutation({
    mutationFn: () =>
      api.reminders.saveRules(
        draft.map((r) => ({ days_offset: r.days_offset, tone: r.tone, channel: r.channel, active: r.active })),
      ),
    onSuccess: (saved) => {
      qc.setQueryData(queryKeys.reminderRules, saved);
      setDirty(false);
      toast("Reminder rules saved");
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't save", "error"),
  });

  return (
    <Card id="reminders">
      <CardHeader
        title="Payment reminders"
        description="Each morning, reminders are prepared for unpaid invoices on these days. You send them from the Debtors page, or switch on automatic WhatsApp sending above."
      />
      <CardBody>
        {rules.isLoading ? (
          <div className="h-24 animate-pulse rounded-xl bg-surface-muted" />
        ) : (
          <ul className="flex flex-col gap-2">
            {draft
              .slice()
              .sort((a, b) => a.days_offset - b.days_offset)
              .map((r) => (
                <li key={r.key} className="flex flex-wrap items-center gap-3 rounded-xl border border-border p-3">
                  <Switch
                    checked={r.active}
                    onCheckedChange={(v) => update(r.key, { active: v })}
                    disabled={!canEdit}
                    aria-label={`${describe(r.days_offset)}: ${r.active ? "on" : "off"}`}
                  />
                  <label className="flex items-center gap-2 text-sm">
                    <span className="sr-only">Days relative to due date</span>
                    <input
                      type="number"
                      min={-30}
                      max={120}
                      value={r.days_offset}
                      disabled={!canEdit}
                      onChange={(e) => update(r.key, { days_offset: Math.max(-30, Math.min(120, Number(e.target.value) || 0)) })}
                      className="money h-9 w-20 rounded-lg border border-border bg-surface px-2 text-right"
                    />
                    <span className="text-foreground-secondary">
                      {r.days_offset < 0 ? "days before due" : r.days_offset === 0 ? "days (on the due date)" : "days after due"}
                    </span>
                  </label>
                  <select
                    value={r.tone}
                    disabled={!canEdit}
                    onChange={(e) => update(r.key, { tone: e.target.value as ReminderTone })}
                    className="h-9 rounded-lg border border-border bg-surface px-2 text-sm"
                    aria-label="Tone"
                  >
                    {TONES.map((t) => (
                      <option key={t.value} value={t.value}>
                        {t.label}
                      </option>
                    ))}
                  </select>
                  <span className="text-xs text-muted">WhatsApp</span>
                  {canEdit && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="ml-auto text-muted hover:bg-danger-soft hover:text-danger-text"
                      onClick={() => {
                        setDirty(true);
                        setDraft((d) => d.filter((x) => x.key !== r.key));
                      }}
                      aria-label={`Remove reminder ${describe(r.days_offset)}`}
                    >
                      <Trash2 />
                    </Button>
                  )}
                </li>
              ))}
          </ul>
        )}
        {duplicate && <p className="mt-2 text-[13px] text-danger-text">Two reminders can&apos;t be on the same day.</p>}
        <p className="mt-3 text-xs text-muted">
          Negative numbers are days before the due date. Reminders only go to customers who have agreed to WhatsApp messages
          (POPIA); others are listed as skipped so you can phone them instead.
        </p>
        {canEdit && (
          <div className="mt-4 flex flex-wrap justify-between gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={draft.length >= 10}
              onClick={() => {
                setDirty(true);
                const next = Math.max(0, ...draft.map((r) => r.days_offset)) + 7;
                setDraft((d) => [...d, { key: Math.random().toString(36).slice(2), days_offset: Math.min(next, 120), tone: "firm", channel: "whatsapp", active: true }]);
              }}
            >
              <Plus aria-hidden /> Add reminder
            </Button>
            <Button type="button" disabled={!dirty || duplicate || save.isPending} onClick={() => save.mutate()}>
              {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
              Save reminders
            </Button>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
