import type { Metadata } from "next";
import { InvoiceDetail } from "@/components/documents/DocumentDetail";

export const metadata: Metadata = { title: "Invoice" };

export default function InvoicePage() {
  return <InvoiceDetail />;
}
