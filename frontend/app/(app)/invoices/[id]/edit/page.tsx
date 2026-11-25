import type { Metadata } from "next";
import { EditDocumentPage } from "@/components/documents/DocumentPages";

export const metadata: Metadata = { title: "Edit invoice" };

export default function EditInvoicePage() {
  return <EditDocumentPage kind="invoice" />;
}
