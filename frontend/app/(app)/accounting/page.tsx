import type { Metadata } from "next";
import { AccountingView } from "@/components/accounting/AccountingView";

export const metadata: Metadata = { title: "Accounting" };

export default function AccountingPage() {
  return <AccountingView />;
}
