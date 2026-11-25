import type { Metadata } from "next";
import { EditDocumentPage } from "@/components/documents/DocumentPages";

export const metadata: Metadata = { title: "Edit quote" };

export default function EditQuotePage() {
  return <EditDocumentPage kind="quote" />;
}
