import type { Metadata } from "next";
import { Suspense } from "react";
import { InvoicesView } from "@/components/documents/DocumentLists";

export const metadata: Metadata = { title: "Invoices" };

export default function InvoicesPage() {
  return (
    <Suspense>
      <InvoicesView />
    </Suspense>
  );
}
