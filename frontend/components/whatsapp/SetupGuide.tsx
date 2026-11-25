"use client";

import { Check, ClipboardCopy, MessageCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import type { WaConfig } from "@/lib/schemas";

function Copy({ text, label }: { text: string; label: string }) {
  const toast = useToast();
  const [done, setDone] = useState(false);
  return (
    <Button
      size="sm"
      variant="ghost"
      aria-label={`Copy ${label}`}
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setDone(true);
          toast(`${label} copied`);
          setTimeout(() => setDone(false), 1500);
        });
      }}
    >
      {done ? <Check aria-hidden /> : <ClipboardCopy aria-hidden />}
    </Button>
  );
}

/**
 * Shown until WHATSAPP_TOKEN / WHATSAPP_PHONE_NUMBER_ID are set on the server. Meanwhile every
 * "WhatsApp" button still works by opening WhatsApp on the owner's phone with the message typed.
 */
export function SetupGuide({ config, compact }: { config: WaConfig | undefined; compact?: boolean }) {
  const [origin, setOrigin] = useState("https://your-app");
  useEffect(() => setOrigin(window.location.origin), []);
  const webhook = `${origin}/api/v1/webhooks/whatsapp`;

  return (
    <Card>
      <CardHeader
        title="Connect the WhatsApp Business API"
        description="Until then, WhatsApp buttons open WhatsApp on your phone with the message ready to send."
        action={<MessageCircle className="size-5 text-muted" aria-hidden />}
      />
      <CardBody className="flex flex-col gap-5 text-sm">
        <ul className="grid gap-2 text-foreground-secondary sm:grid-cols-2">
          <li>Invoices, quotes and statements arrive as PDFs with a link to view them online</li>
          <li>Delivery and read receipts on everything you send</li>
          <li>Customer replies (and proof-of-payment photos) in one inbox</li>
          <li>Reminders and your monthly report sent automatically, if you want</li>
        </ul>
        {!compact && (
          <ol className="flex list-decimal flex-col gap-3 pl-5">
            <li>
              In Meta Business Manager, create a WhatsApp Business app and add your business phone number.
            </li>
            <li>
              Ask your administrator to set <code>WHATSAPP_TOKEN</code>, <code>WHATSAPP_PHONE_NUMBER_ID</code>,{" "}
              <code>WHATSAPP_APP_SECRET</code> and <code>WHATSAPP_VERIFY_TOKEN</code> on the server.
            </li>
            <li>
              <span className="block">Set the webhook URL (subscribe to &quot;messages&quot;):</span>
              <span className="mt-1 flex items-center gap-1 rounded-lg bg-surface-muted px-2.5 py-1.5 font-mono text-[12px] break-all">
                <span className="flex-1">{webhook}</span>
                <Copy text={webhook} label="Webhook URL" />
              </span>
            </li>
            <li>
              Submit these templates for approval (category Utility, language English). For the URL button use{" "}
              <code className="break-all">{origin}/d/{"{{1}}"}</code>.
              <ul className="mt-2 flex flex-col gap-2">
                {(config?.templates ?? []).map((t) => (
                  <li key={t.name} className="rounded-xl border border-border p-3">
                    <p className="flex items-center justify-between gap-2 font-mono text-[12px] font-semibold">
                      {t.name}
                      <Copy text={t.body} label={`${t.name} text`} />
                    </p>
                    <p className="mt-1 text-[13px] text-foreground-secondary">{t.body}</p>
                    <p className="mt-1 text-xs text-muted">
                      {t.header_document ? "Header: document" : "No header"}
                      {t.button ? ` · Button: "${t.button}" (URL)` : ""}
                    </p>
                  </li>
                ))}
              </ul>
            </li>
          </ol>
        )}
      </CardBody>
    </Card>
  );
}
