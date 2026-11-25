"use client";

import { useSession } from "@/components/layout/AppShell";
import { useWhatsAppConfig } from "@/components/whatsapp/useWhatsApp";

/** Unread count for a nav item (only WhatsApp has one). */
export function useUnread(href: string): number {
  const { business } = useSession();
  const config = useWhatsAppConfig(business.role !== "accountant");
  if (href !== "/whatsapp" || !config.data?.enabled) return 0;
  return config.data.unread;
}
