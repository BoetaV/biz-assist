import type { Metadata } from "next";
import { WhatsAppView } from "@/components/whatsapp/WhatsAppView";

export const metadata: Metadata = { title: "WhatsApp" };

export default function Page() {
  return <WhatsAppView />;
}
