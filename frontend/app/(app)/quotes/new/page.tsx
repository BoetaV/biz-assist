import type { Metadata } from "next";
import { Suspense } from "react";
import { NewDocumentPage } from "@/components/documents/DocumentPages";

export const metadata: Metadata = { title: "New quote" };

export default function NewQuotePage() {
  return (
    <Suspense>
      <NewDocumentPage kind="quote" />
    </Suspense>
  );
}
