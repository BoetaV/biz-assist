import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Suspense } from "react";
import { BillingView } from "@/components/billing/BillingView";
import { PageHeader } from "@/components/layout/PageHeader";

export const metadata: Metadata = { title: "Plan & billing" };

export default function BillingPage() {
  return (
    <div className="mx-auto max-w-4xl">
      <Link
        href="/settings"
        className="mb-3 inline-flex items-center gap-1.5 rounded-md text-sm font-medium text-foreground-secondary hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> Settings
      </Link>
      <PageHeader title="Plan & billing" description="Your plan, what you've used this month, and upgrades." />
      <Suspense>
        <BillingView />
      </Suspense>
    </div>
  );
}
