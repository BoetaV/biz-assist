"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { whatsappMessageLink } from "@/lib/format";
import type { WaMessage, WaSendPayload } from "@/lib/schemas";

/** Is the WhatsApp Business API connected? Also carries the unread count for the nav badge. */
/** `enabled: false` for accountants, who can't see WhatsApp at all. */
export function useWhatsAppConfig(enabled = true) {
  return useQuery({
    queryKey: queryKeys.waStatus,
    queryFn: api.whatsapp.status,
    enabled,
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Messages go through the worker: wait (briefly) to tell the owner whether it went. */
export async function waitUntilSent(message: WaMessage): Promise<WaMessage> {
  let m = message;
  for (let i = 0; i < 20 && m.status === "queued"; i++) {
    await sleep(i < 5 ? 800 : 1500);
    m = await api.whatsapp.message(m.id);
  }
  return m;
}

/**
 * Without the API (not set up yet), WhatsApp still works the manual way: we open WhatsApp on
 * the owner's phone with the message typed out, including a link to view the document online.
 */
export type ClickToChat = {
  phone: string | null;
  message: (link: string | null) => string;
  share?: { kind: "invoice" | "quote" | "statement"; id: string };
  /** e.g. mark a draft as sent (numbering it) before sharing it. */
  prepare?: () => Promise<void>;
};

type Result = { mode: "api"; message: WaMessage } | { mode: "link" };

export function useWhatsAppSend({ onDone }: { onDone?: () => void } = {}) {
  const qc = useQueryClient();
  const toast = useToast();
  const config = useWhatsAppConfig();

  const mutation = useMutation({
    mutationFn: async ({ payload, fallback }: { payload: WaSendPayload; fallback: ClickToChat }): Promise<Result> => {
      if (config.data?.can_send) {
        const queued = await api.whatsapp.send(payload);
        return { mode: "api", message: await waitUntilSent(queued) };
      }
      // Open the tab now, inside the click, so pop-up blockers allow it.
      const tab = window.open("", "_blank");
      try {
        await fallback.prepare?.();
        const link = fallback.share ? (await api.whatsapp.shareLink(fallback.share.kind, fallback.share.id)).url : null;
        const url = whatsappMessageLink(fallback.phone, fallback.message(link));
        if (tab) tab.location.href = url;
        else window.open(url, "_blank", "noopener");
        return { mode: "link" };
      } catch (err) {
        tab?.close();
        throw err;
      }
    },
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: ["whatsapp"] });
      void qc.invalidateQueries({ queryKey: queryKeys.invoices });
      void qc.invalidateQueries({ queryKey: queryKeys.quotes });
      void qc.invalidateQueries({ queryKey: ["reminders"] });
      if (result.mode === "link") toast("Opened in WhatsApp");
      else if (result.message.status === "failed")
        toast(`Not sent: ${result.message.error ?? "WhatsApp refused the message."}`, "error");
      else if (result.message.status === "queued") toast("Queued: it will go out in a moment");
      else toast("Sent on WhatsApp");
      onDone?.();
    },
    onError: (err) => toast(err instanceof ApiError ? err.userMessage : "Couldn't send on WhatsApp", "error"),
  });

  return {
    enabled: config.data?.can_send ?? false,
    send: (payload: WaSendPayload, fallback: ClickToChat) => mutation.mutate({ payload, fallback }),
    pending: mutation.isPending,
  };
}
