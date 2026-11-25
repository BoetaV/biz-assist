"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, ChevronsUpDown, Plus, Search, X } from "lucide-react";
import { useId, useRef, useState } from "react";
import { CustomerFormPanel } from "@/components/customers/CustomerFormPanel";
import { api, queryKeys } from "@/lib/api";
import { formatPhone } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { Customer } from "@/lib/schemas";
import { cn } from "@/lib/utils";

type Picked = { id: string; name: string; address: string | null; email: string | null; phone_whatsapp: string | null };

/** Searchable customer combobox with "add new" inline. */
export function CustomerPicker({
  value,
  onChange,
  invalid,
  describedBy,
  warnNoAddress,
}: {
  value: Picked | null;
  onChange: (c: Picked) => void;
  invalid?: boolean;
  describedBy?: string;
  /** Nudge when the chosen customer has no address (required on big tax invoices). */
  warnNoAddress?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [active, setActive] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const full = useQuery({
    queryKey: queryKeys.customer(value?.id ?? ""),
    queryFn: () => api.customers.get(value!.id),
    enabled: editOpen && !!value,
  });
  const q = useDebounced(search.trim(), 200);
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);

  const results = useQuery({
    queryKey: queryKeys.customerList({ q, limit: 8 }),
    queryFn: () => api.customers.list({ q: q || undefined, limit: 8 }),
    enabled: open,
  });
  const items = results.data?.items ?? [];
  // Index items.length is the "add new" row.
  const count = items.length + 1;

  const choose = (c: Customer | Picked) => {
    onChange({ id: c.id, name: c.name, address: c.address, email: c.email, phone_whatsapp: c.phone_whatsapp });
    setOpen(false);
    setSearch("");
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => (a + 1) % count);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (a - 1 + count) % count);
    } else if (e.key === "Enter" && open) {
      e.preventDefault();
      const item = items[active];
      if (item) choose(item);
      else {
        setOpen(false);
        setCreateOpen(true);
      }
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };

  if (value && !open) {
    return (
      <>
        <div className={cn("flex flex-wrap items-start gap-x-3 gap-y-1 rounded-xl border border-border bg-surface p-3", invalid && "border-danger")}>
          <div className="min-w-[12rem] flex-1 text-sm">
            <p className="font-semibold text-foreground">{value.name}</p>
            <p className="mt-0.5 truncate text-[13px] text-muted">
              {[value.email, value.phone_whatsapp && formatPhone(value.phone_whatsapp)].filter(Boolean).join(" · ") ||
                "No contact details"}
            </p>
            {value.address && <p className="mt-0.5 truncate text-[13px] text-muted">{value.address.split("\n").join(", ")}</p>}
            {warnNoAddress && !value.address?.trim() && (
              <p className="mt-1.5 text-[13px] text-warning-text">
                No address on file: required on tax invoices over R5 000.{" "}
                <button type="button" onClick={() => setEditOpen(true)} className="font-semibold underline">
                  Add it
                </button>
              </p>
            )}
          </div>
          <div className="ml-auto flex">
          <button
            type="button"
            onClick={() => setEditOpen(true)}
            className="inline-flex h-9 items-center rounded-lg px-2.5 text-sm font-medium text-foreground-secondary hover:bg-surface-muted"
          >
            Edit
          </button>
          <button
            type="button"
            onClick={() => {
              setOpen(true);
              setTimeout(() => inputRef.current?.focus(), 0);
            }}
            className="inline-flex h-9 items-center gap-1 rounded-lg px-2.5 text-sm font-medium text-primary-strong hover:bg-primary-soft"
          >
            <ChevronsUpDown className="size-4" aria-hidden /> Change
          </button>
          </div>
        </div>
        <CustomerFormPanel open={createOpen} onOpenChange={setCreateOpen} onSaved={choose} />
        {full.data && (
          <CustomerFormPanel open={editOpen} onOpenChange={setEditOpen} customer={full.data} onSaved={choose} />
        )}
      </>
    );
  }

  return (
    <div className="relative">
      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted" aria-hidden />
        <input
          ref={inputRef}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open ? `${listId}-${active}` : undefined}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          aria-label="Customer"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOpen(true);
            setActive(0);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={onKey}
          placeholder="Search or add a customer"
          className="h-11 w-full rounded-xl border border-border bg-surface pr-10 pl-10 text-[15px] placeholder:text-muted focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-primary/30 aria-[invalid=true]:border-danger sm:h-10 sm:text-sm"
        />
        {value && (
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => setOpen(false)}
            className="absolute top-1/2 right-1.5 grid size-8 -translate-y-1/2 place-items-center rounded-lg text-muted hover:bg-surface-muted"
            aria-label="Keep current customer"
          >
            <X className="size-4" />
          </button>
        )}
      </div>
      {open && (
        <ul
          id={listId}
          role="listbox"
          className="absolute inset-x-0 top-full z-30 mt-1.5 max-h-72 overflow-y-auto rounded-xl border border-border bg-surface p-1.5 shadow-overlay"
        >
          {items.map((c, i) => (
            <li
              key={c.id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choose(c)}
              onMouseEnter={() => setActive(i)}
              className={cn("flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm", i === active && "bg-primary-soft")}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">{c.name}</span>
                {(c.contact_person || c.email) && (
                  <span className="block truncate text-xs text-muted">{c.contact_person ?? c.email}</span>
                )}
              </span>
              {value?.id === c.id && <Check className="size-4 text-primary-strong" aria-hidden />}
            </li>
          ))}
          {results.isSuccess && items.length === 0 && (
            <li className="px-3 py-2 text-sm text-muted">No customers match{q ? ` "${q}"` : ""}.</li>
          )}
          <li
            id={`${listId}-${items.length}`}
            role="option"
            aria-selected={active === items.length}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              setOpen(false);
              setCreateOpen(true);
            }}
            onMouseEnter={() => setActive(items.length)}
            className={cn(
              "mt-1 flex cursor-pointer items-center gap-2 rounded-lg border-t border-border px-3 py-2.5 text-sm font-medium text-primary-strong",
              active === items.length && "bg-primary-soft",
            )}
          >
            <Plus className="size-4" aria-hidden />
            {q ? `Add "${q}" as a new customer` : "Add a new customer"}
          </li>
        </ul>
      )}
      <CustomerFormPanel open={createOpen} onOpenChange={setCreateOpen} onSaved={choose} initialName={q} />
    </div>
  );
}

export type { Picked as PickedCustomer };
