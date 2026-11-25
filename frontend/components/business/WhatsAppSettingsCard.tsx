"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed } from "lucide-react";
import Link from "next/link";
import { useSession } from "@/components/layout/AppShell";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { useWhatsAppConfig } from "@/components/whatsapp/useWhatsApp";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatPhone } from "@/lib/format";

type Toggle = "wa_auto_reminders" | "wa_monthly_report";

const TOGGLES: { key: Toggle; label: string; hint: string }[] = [
  {
    key: "wa_auto_reminders",
    label: "Send payment reminders automatically",
    hint: "Every morning, reminders from your rules go out on WhatsApp without you pressing send. Only to customers who've agreed to WhatsApp messages.",
  },
  {
    key: "wa_monthly_report",
    label: "WhatsApp me the monthly report",
    hint: "On the 1st, to the owner's phone (or the business phone in your profile), with the PDF attached.",
  },
];

export function WhatsAppSettingsCard({ canEdit }: { canEdit: boolean }) {
  const { business } = useSession();
  const config = useWhatsAppConfig();
  const qc = useQueryClient();
  const toast = useToast();
  const connected = config.data?.enabled ?? false;

  const save = useMutation({
    mutationFn: (patch: Partial<Record<Toggle, boolean>>) => api.business.updateSettings(patch),
    onSuccess: (b) => {
      qc.setQueryData(queryKeys.business(b.id), b);
      void qc.invalidateQueries({ queryKey: ["business"] });
      toast("Saved");
    },
    onError: (e) => toast(e instanceof ApiError ? e.userMessage : "Couldn't save", "error"),
  });

  return (
    <Card>
      <CardHeader title="WhatsApp" description="How Biz-Assist uses WhatsApp for your business" />
      <CardBody className="flex flex-col gap-4">
        <p className="flex items-start gap-2 text-sm">
          {connected ? (
            <>
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
              <span>
                Connected{config.data?.display_number ? ` on ${formatPhone(config.data.display_number)}` : ""}. Documents go out
                as PDFs with a link, and replies land in your{" "}
                <Link href="/whatsapp" className="font-medium text-primary-strong hover:underline">
                  inbox
                </Link>
                .
              </span>
            </>
          ) : (
            <>
              <CircleDashed className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
              <span>
                Not connected: WhatsApp buttons open WhatsApp on your phone with the message ready.{" "}
                <Link href="/whatsapp" className="font-medium text-primary-strong hover:underline">
                  How to connect
                </Link>
              </span>
            </>
          )}
        </p>
        <ul className="flex flex-col divide-y divide-border">
          {TOGGLES.map((t) => (
            <li key={t.key} className="flex items-start justify-between gap-4 py-3 first:pt-0 last:pb-0">
              <label htmlFor={t.key} className="min-w-0 text-sm">
                <span className="block font-medium">{t.label}</span>
                <span className="block text-[13px] text-muted">{t.hint}</span>
                {!connected && <span className="mt-0.5 block text-xs text-warning-text">Starts working once WhatsApp is connected.</span>}
              </label>
              <Switch
                id={t.key}
                checked={business[t.key]}
                disabled={!canEdit || save.isPending}
                onCheckedChange={(v) => save.mutate({ [t.key]: v })}
              />
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
