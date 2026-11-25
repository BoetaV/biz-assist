import type { Metadata } from "next";
import { Suspense } from "react";
import { NewDocumentPage } from "@/components/documents/DocumentPages";

export const metadata: Metadata = { title: "New invoice" };

export default function NewInvoicePage() {
  return (
    <Suspense>
      <NewDocumentPage kind="invoice" />
    </Suspense>
  );
}
