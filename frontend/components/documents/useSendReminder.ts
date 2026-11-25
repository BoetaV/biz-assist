"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/ui/toast";
import { useWhatsAppConfig, waitUntilSent } from "@/components/whatsapp/useWhatsApp";
import { ApiError, api } from "@/lib/api";
import { whatsappMessageLink } from "@/lib/format";
import type { Reminder, WaMessage } from "@/lib/schemas";

/** Open WhatsApp with a reminder filled in (used when the Business API isn't connected). */
export function openReminderInWhatsApp(r: Pick<Reminder, "phone_whatsapp" | "message">, tab?: Window | null) {
  const url = whatsappMessageLink(r.phone_whatsapp, r.message);
  if (tab) tab.location.href = url;
  else window.open(url, "_blank", "noopener");
}

type Outcome = { reminder: Reminder; message: WaMessage | null };

/** Toast text for a reminder that went through the API. */
export function reminderToast(message: WaMessage): [string, "error"?] {
  if (message.status === "failed") return [`Reminder not sent: ${message.error ?? "WhatsApp refused it."}`, "error"];
  if (message.status === "queued") return ["Reminder queued: it will go out in a moment"];
  return ["Reminder sent on WhatsApp"];
}

/**
 * "Send reminder" on an invoice: the server writes the message (tone depends on how late it
 * is). With the WhatsApp Business API it's sent straight away (as an approved template, or
 * word for word inside the 24-hour window); otherwise WhatsApp opens with it ready to send.
 */
export function useSendReminder() {
  const qc = useQueryClient();
  const toast = useToast();
  const config = useWhatsAppConfig();
  return useMutation({
    mutationFn: async (invoiceId: string): Promise<Outcome> => {
      if (config.data?.enabled) {
        const reminder = await api.invoices.remind(invoiceId);
        const queued = await api.whatsapp.send({ kind: "reminder", id: reminder.id });
        return { reminder, message: await waitUntilSent(queued) };
      }
      const tab = window.open("", "_blank");
      try {
        const r = await api.invoices.remind(invoiceId);
        openReminderInWhatsApp(r, tab);
        await api.reminders.mark(r.id, "sent");
        return { reminder: r, message: null };
      } catch (err) {
        tab?.close();
        throw err;
      }
    },
    onSuccess: ({ reminder: r, message }) => {
      void qc.invalidateQueries({ queryKey: ["reminders"] });
      void qc.invalidateQueries({ queryKey: ["whatsapp"] });
      if (message) toast(...reminderToast(message));
      else if (r.skip_reason) toast(`Reminder opened in WhatsApp. Note: ${r.skip_reason.toLowerCase()}.`);
      else toast("Reminder opened in WhatsApp");
    },
    onError: (err) => toast(err instanceof ApiError ? err.userMessage : "Couldn't prepare the reminder", "error"),
  });
}
