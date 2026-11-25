"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { cn } from "@/lib/utils";
import { SlideOver } from "./SlideOver";
import { useSession } from "./AppShell";
import { CREATE_ACTIONS, canCreate, isActive, mobileTabsFor, type NavItem } from "./nav";
import { useUnread } from "./useUnread";

/** Phone navigation: everything reachable with the thumb, "New" in the middle. */
export function MobileNav() {
  const pathname = usePathname();
  const [createOpen, setCreateOpen] = useState(false);
  const { business } = useSession();
  const tabs = mobileTabsFor(business.role);
  const [left, right] = [tabs.slice(0, 2), tabs.slice(2)];
  const create = canCreate(business.role);

  return (
    <>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden"
      >
        <ul className="grid h-16 grid-cols-5 items-center">
          {left.map((item) => (
            <Tab key={item.href} item={item} active={isActive(pathname, item.href)} />
          ))}
          <li className="flex justify-center">
            {create && (
              <button
                type="button"
                onClick={() => setCreateOpen(true)}
                className="grid size-12 place-items-center rounded-2xl bg-primary-strong text-white shadow-overlay"
                aria-label="Create new"
              >
                <Plus className="size-6" />
              </button>
            )}
          </li>
          {right.map((item) => (
            <Tab key={item.href} item={item} active={isActive(pathname, item.href)} />
          ))}
        </ul>
      </nav>

      <SlideOver open={createOpen} onOpenChange={setCreateOpen} title="Create">
        <ul className="grid grid-cols-2 gap-2">
          {CREATE_ACTIONS.map(({ href, label, icon: Icon }) => (
            <li key={href}>
              <Link
                href={href}
                onClick={() => setCreateOpen(false)}
                className="flex h-20 flex-col items-start justify-between rounded-2xl border border-border bg-surface-muted p-3 text-sm font-medium text-foreground active:bg-primary-soft"
              >
                <Icon className="size-5 text-primary-strong" aria-hidden />
                {label}
              </Link>
            </li>
          ))}
        </ul>
      </SlideOver>
    </>
  );
}

function Tab({ item, active }: { item: NavItem; active: boolean }) {
  const Icon = item.icon;
  const unread = useUnread(item.href);
  return (
    <li>
      <Link
        href={item.href}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex h-16 flex-col items-center justify-center gap-1 text-[11px] font-medium",
          active ? "text-primary-strong" : "text-muted",
        )}
      >
        <span className="relative">
          <Icon className="size-[22px]" aria-hidden strokeWidth={active ? 2.25 : 1.75} />
          {unread > 0 && (
            <span className="absolute -top-1.5 -right-2.5 grid min-w-[18px] place-items-center rounded-full bg-primary-strong px-1 text-[10px] font-semibold text-white ring-2 ring-surface">
              {unread}
              <span className="sr-only"> unread</span>
            </span>
          )}
        </span>
        {item.label}
      </Link>
    </li>
  );
}
