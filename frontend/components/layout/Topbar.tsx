"use client";

import { Bell, Search } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import type { Business, Me } from "@/lib/schemas";
import { BusinessSwitcher } from "./BusinessSwitcher";
import { Logo } from "./Logo";
import { NewMenu } from "./NewMenu";

export function Topbar({
  me,
  business,
  onOpenSearch,
}: {
  me: Me;
  business: Business;
  onOpenSearch: () => void;
}) {
  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b border-border bg-background/85 px-4 backdrop-blur-md sm:gap-3 lg:px-8">
      <Link href="/dashboard" className="rounded-xl md:hidden" aria-label="Biz-Assist home">
        <Logo compact />
      </Link>

      {/* Search: full field on desktop, icon on phones. Both open the command menu. */}
      <button
        type="button"
        onClick={onOpenSearch}
        className="hidden h-10 w-full max-w-md items-center gap-2.5 rounded-xl border border-border bg-surface px-3.5 text-sm text-muted shadow-card hover:border-primary/40 md:flex"
      >
        <Search className="size-4" aria-hidden />
        <span className="flex-1 text-left">Search customers, invoices, actions…</span>
        <kbd className="rounded-md border border-border px-1.5 py-0.5 text-[11px]">Ctrl K</kbd>
      </button>

      <div className="ml-auto flex items-center gap-1 sm:gap-2">
        <Button variant="ghost" size="icon" className="md:hidden" onClick={onOpenSearch} aria-label="Search">
          <Search className="size-5!" />
        </Button>
        <Button variant="ghost" size="icon" aria-label="Notifications (none yet)">
          <Bell className="size-5!" />
        </Button>
        {business.role !== "accountant" && (
          <div className="hidden md:block">
            <NewMenu />
          </div>
        )}
        <BusinessSwitcher me={me} business={business} />
      </div>
    </header>
  );
}
