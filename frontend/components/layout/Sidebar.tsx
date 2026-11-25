"use client";

import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";
import { useSession } from "./AppShell";
import { SETTINGS_ITEM, isActive, navGroupsFor, type NavItem } from "./nav";
import { useUnread } from "./useUnread";

/**
 * Hidden on phones (bottom bar instead), icon-only on tablets, full on desktop.
 * On desktop the owner can collapse it to icons too.
 */
export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const pathname = usePathname();
  const { business } = useSession();

  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-border bg-surface md:flex",
        "w-[76px]",
        collapsed ? "lg:w-[76px]" : "lg:w-64",
      )}
    >
      <div className="flex h-16 items-center px-5">
        <Link href="/dashboard" className="rounded-xl" aria-label="Biz-Assist home">
          <Logo compact className={cn(!collapsed && "lg:hidden")} />
          <Logo className={cn("hidden", !collapsed && "lg:flex")} />
        </Link>
      </div>

      <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 pb-4">
        {navGroupsFor(business.role).map((group) => (
          <div key={group.label} className="mt-4 first:mt-2">
            <p
              className={cn(
                "mb-1 hidden px-3 text-[11px] font-semibold tracking-wider text-muted uppercase",
                !collapsed && "lg:block",
              )}
            >
              {group.label}
            </p>
            <ul className="flex flex-col gap-0.5">
              {group.items.map((item) => (
                <li key={item.href}>
                  <SidebarLink item={item} active={isActive(pathname, item.href)} collapsed={collapsed} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      <div className="flex flex-col gap-0.5 border-t border-border p-3">
        <SidebarLink
          item={SETTINGS_ITEM}
          active={isActive(pathname, SETTINGS_ITEM.href)}
          collapsed={collapsed}
        />
        <button
          type="button"
          onClick={onToggle}
          className="hidden h-10 items-center gap-3 rounded-xl px-3 text-sm text-muted hover:bg-surface-muted hover:text-foreground lg:flex"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? <PanelLeftOpen className="size-5" /> : <PanelLeftClose className="size-5" />}
          {!collapsed && <span>Collapse</span>}
        </button>
      </div>
    </aside>
  );
}

function SidebarLink({ item, active, collapsed }: { item: NavItem; active: boolean; collapsed: boolean }) {
  const Icon = item.icon;
  const unread = useUnread(item.href);
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      title={item.label}
      className={cn(
        "group flex h-10 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors",
        "justify-center",
        !collapsed && "lg:justify-start",
        active
          ? "bg-primary-soft text-primary-strong"
          : "text-foreground-secondary hover:bg-surface-muted hover:text-foreground",
      )}
    >
      <span className="relative">
        <Icon className="size-5 shrink-0" aria-hidden />
        {unread > 0 && (
          <span aria-hidden className={cn("absolute -top-1 -right-1 size-2.5 rounded-full bg-primary-strong ring-2 ring-surface", !collapsed && "lg:hidden")} />
        )}
      </span>
      <span className={cn("sr-only", !collapsed && "lg:not-sr-only lg:flex-1")}>{item.label}</span>
      {unread > 0 && (
        <span className={cn("sr-only", !collapsed && "lg:not-sr-only")}>
          <span className="grid min-w-5 place-items-center rounded-full bg-primary-strong px-1.5 text-[11px] font-semibold text-white">
            {unread}
            <span className="sr-only"> unread</span>
          </span>
        </span>
      )}
    </Link>
  );
}
