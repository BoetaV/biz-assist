"use client";

import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Check, ChevronsUpDown, LogOut, Plus } from "lucide-react";
import Link from "next/link";
import { api, setActiveBusinessId } from "@/lib/api";
import type { Business, Me } from "@/lib/schemas";

export function BusinessSwitcher({ me, business }: { me: Me; business: Business }) {
  const switchTo = (id: string) => {
    setActiveBusinessId(id);
    // Full reload: nothing cached for the previous business can survive the switch.
    window.location.assign("/dashboard");
  };

  const signOut = async () => {
    await api.auth.logout().catch(() => undefined);
    setActiveBusinessId(null);
    window.location.assign("/login");
  };

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger className="flex h-10 max-w-56 items-center gap-2.5 rounded-xl px-2 text-left hover:bg-surface-muted">
        <BusinessAvatar name={business.name} logoUrl={business.logo_url} />
        <span className="hidden min-w-0 flex-col leading-tight sm:flex">
          <span className="truncate text-sm font-semibold text-foreground">
            {business.trading_name ?? business.name}
          </span>
          <span className="truncate text-xs text-muted">{me.user.name}</span>
        </span>
        <ChevronsUpDown className="hidden size-4 shrink-0 text-muted sm:block" aria-hidden />
        <span className="sr-only">Switch business or sign out</span>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={8}
          className="z-50 w-64 rounded-[14px] border border-border bg-surface p-1.5 shadow-overlay"
        >
          <DropdownMenu.Label className="px-3 pt-1.5 pb-1 text-xs font-medium text-muted">
            Businesses
          </DropdownMenu.Label>
          {me.businesses.map((b) => (
            <DropdownMenu.Item
              key={b.id}
              onSelect={() => b.id !== business.id && switchTo(b.id)}
              className="flex h-11 cursor-pointer items-center gap-2.5 rounded-lg px-2.5 text-sm outline-none data-[highlighted]:bg-surface-muted"
            >
              <BusinessAvatar name={b.name} logoUrl={b.logo_url} />
              <span className="min-w-0 flex-1 truncate">{b.name}</span>
              {b.id === business.id && <Check className="size-4 text-primary-strong" aria-label="Current" />}
            </DropdownMenu.Item>
          ))}
          <DropdownMenu.Item asChild>
            <Link
              href="/onboarding?another=1"
              className="flex h-10 items-center gap-2.5 rounded-lg px-2.5 text-sm text-foreground-secondary outline-none data-[highlighted]:bg-surface-muted"
            >
              <Plus className="size-4" aria-hidden />
              Add a business
            </Link>
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="my-1.5 h-px bg-border" />
          <DropdownMenu.Item
            onSelect={signOut}
            className="flex h-10 cursor-pointer items-center gap-2.5 rounded-lg px-2.5 text-sm text-foreground-secondary outline-none data-[highlighted]:bg-surface-muted"
          >
            <LogOut className="size-4" aria-hidden />
            Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

export function BusinessAvatar({ name, logoUrl }: { name: string; logoUrl: string | null }) {
  if (logoUrl) {
    // eslint-disable-next-line @next/next/no-img-element -- user-uploaded logos on R2 / local media
    return <img src={logoUrl} alt="" className="size-8 shrink-0 rounded-lg border border-border object-contain bg-white" />;
  }
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");
  return (
    <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-xs font-bold text-primary-strong">
      {initials}
    </span>
  );
}
