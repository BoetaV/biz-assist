"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { Command } from "cmdk";
import { Plus, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSession } from "./AppShell";
import { CREATE_ACTIONS, SETTINGS_ITEM, canCreate, navGroupsFor, type NavItem } from "./nav";

export function CommandMenu({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        onOpenChange(!open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  const go = (href: string) => {
    onOpenChange(false);
    router.push(href);
  };

  const { business } = useSession();
  const pages: NavItem[] = [...navGroupsFor(business.role).flatMap((g) => g.items), SETTINGS_ITEM];
  const actions = canCreate(business.role) ? CREATE_ACTIONS : [];

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-900/30 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed inset-x-3 top-[12vh] z-50 mx-auto max-w-xl overflow-hidden rounded-[16px] border border-border bg-surface shadow-overlay outline-none">
          <Dialog.Title className="sr-only">Search and commands</Dialog.Title>
          <Dialog.Description className="sr-only">
            Jump to a page or create something new
          </Dialog.Description>
          <Command label="Search and commands" className="flex flex-col">
            <div className="flex items-center gap-2 border-b border-border px-4">
              <Search className="size-4 text-muted" aria-hidden />
              <Command.Input
                placeholder="Search pages and actions…"
                className="h-12 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted"
              />
              <kbd className="hidden rounded-md border border-border px-1.5 py-0.5 text-[11px] text-muted sm:block">
                Esc
              </kbd>
            </div>
            <Command.List className="max-h-[50vh] overflow-y-auto p-2">
              <Command.Empty className="px-3 py-6 text-center text-sm text-muted">
                No results. Customers and invoices become searchable once you add them.
              </Command.Empty>
              <Command.Group heading="Create" className="cmdk-group" hidden={!actions.length}>
                {actions.map((a) => (
                  <Item key={a.href} item={a} prefix={<Plus className="size-3.5" />} onSelect={go} />
                ))}
              </Command.Group>
              <Command.Group heading="Go to" className="cmdk-group">
                {pages.map((p) => (
                  <Item key={p.href} item={p} onSelect={go} />
                ))}
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Item({
  item,
  prefix,
  onSelect,
}: {
  item: NavItem;
  prefix?: React.ReactNode;
  onSelect: (href: string) => void;
}) {
  const Icon = item.icon;
  return (
    <Command.Item
      value={`${prefix ? "new " : ""}${item.label}`}
      onSelect={() => onSelect(item.href)}
      className="flex h-11 cursor-pointer items-center gap-3 rounded-xl px-3 text-sm text-foreground-secondary data-[selected=true]:bg-primary-soft data-[selected=true]:text-primary-strong"
    >
      <Icon className="size-4" aria-hidden />
      <span className="flex items-center gap-1">
        {prefix && <span className="text-muted">New</span>}
        {item.label}
      </span>
    </Command.Item>
  );
}
