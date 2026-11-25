import type { Metadata } from "next";
import { QuoteDetail } from "@/components/documents/DocumentDetail";

export const metadata: Metadata = { title: "Quote" };

export default function QuotePage() {
  return <QuoteDetail />;
}
