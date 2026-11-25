"use client";

import { Suspense } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Inbox } from "./Inbox";
import { SetupGuide } from "./SetupGuide";
import { useWhatsAppConfig } from "./useWhatsApp";
import { formatPhone } from "@/lib/format";

export function WhatsAppView() {
  const config = useWhatsAppConfig();
  const c = config.data;
  return (
    <>
      <PageHeader
        title="WhatsApp"
        description={
          c?.enabled
            ? `Conversations with your customers${c.display_number ? ` on ${formatPhone(c.display_number)}` : ""}.`
            : "Send documents and chat with customers from one inbox."
        }
      />
      {config.isLoading ? (
        <div className="card h-96 animate-pulse" />
      ) : c?.enabled ? (
        <Suspense>
          <Inbox />
        </Suspense>
      ) : (
        <SetupGuide config={c} />
      )}
    </>
  );
}
