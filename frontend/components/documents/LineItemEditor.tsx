"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Package, Percent, Plus, Trash2 } from "lucide-react";
import { useId, useState } from "react";
import {
  Controller,
  useFieldArray,
  useWatch,
  type Control,
  type FieldErrors,
  type UseFormRegister,
  type UseFormSetValue,
} from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, queryKeys } from "@/lib/api";
import { formatZAR, parseMoneyInput } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { DocumentFormValues, Product } from "@/lib/schemas";
import { lineNetCents, centsToString } from "@/lib/totals";
import { cn } from "@/lib/utils";

export function newLine(): DocumentFormValues["lines"][number] {
  return {
    key: Math.random().toString(36).slice(2),
    product_id: null,
    description: "",
    unit: "",
    qty: "1",
    unit_price: "",
    discount_pct: "",
    vat_applicable: true,
  };
}

/**
 * Line items. Each line is a card on phones and a row on desktop. Typing in the description
 * searches saved products; picking one fills in price, unit and VAT.
 */
export function LineItemEditor({
  control,
  register,
  setValue,
  errors,
  vatRegistered,
}: {
  control: Control<DocumentFormValues>;
  register: UseFormRegister<DocumentFormValues>;
  setValue: UseFormSetValue<DocumentFormValues>;
  errors: FieldErrors<DocumentFormValues>;
  vatRegistered: boolean;
}) {
  const { fields, append, remove, move } = useFieldArray({ control, name: "lines", keyName: "fieldKey" });
  const [showDiscount, setShowDiscount] = useState(false);
  const lines = useWatch({ control, name: "lines" });
  const anyDiscount = showDiscount || lines.some((l) => l.discount_pct && l.discount_pct !== "0");

  return (
    <div>
      {/* Desktop column headings */}
      <div
        className={cn(
          "hidden gap-2 px-1 pb-2 text-xs font-semibold tracking-wide text-muted uppercase lg:grid",
          anyDiscount ? "lg:grid-cols-[1fr_72px_112px_72px_104px_36px]" : "lg:grid-cols-[1fr_72px_112px_104px_36px]",
        )}
        aria-hidden
      >
        <span>Item</span>
        <span className="text-right">Qty</span>
        <span className="text-right">Price</span>
        {anyDiscount && <span className="text-right">Disc %</span>}
        <span className="text-right">Amount</span>
        <span />
      </div>

      <ol className="flex flex-col gap-3 lg:gap-2">
        {fields.map((field, i) => {
          const lineErrors = errors.lines?.[i];
          const line = lines[i];
          const price = line ? parseMoneyInput(line.unit_price) : null;
          const amount =
            line && price !== null
              ? centsToString(lineNetCents({ qty: line.qty, unitPrice: price, discountPct: line.discount_pct, vatRate: 0 }))
              : null;
          return (
            <li
              key={field.fieldKey}
              className="rounded-2xl border border-border bg-surface p-3 lg:rounded-xl lg:border-0 lg:bg-transparent lg:p-0"
            >
              <div
                className={cn(
                  "grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-2 lg:items-start",
                  anyDiscount ? "lg:grid-cols-[1fr_72px_112px_72px_104px_36px]" : "lg:grid-cols-[1fr_72px_112px_104px_36px]",
                )}
              >
                <div className="col-span-2 lg:col-span-1">
                  <DescriptionWithProducts
                    index={i}
                    register={register}
                    setValue={setValue}
                    vatRegistered={vatRegistered}
                    invalid={!!lineErrors?.description}
                  />
                  {lineErrors?.description && <FieldError>{lineErrors.description.message}</FieldError>}
                </div>
                <label className="flex flex-col gap-1">
                  <span className="text-xs text-muted lg:sr-only">Qty</span>
                  <Input
                    {...register(`lines.${i}.qty`)}
                    inputMode="decimal"
                    aria-invalid={!!lineErrors?.qty || undefined}
                    className="money text-right"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-xs text-muted lg:sr-only">Unit price (R, excl. VAT)</span>
                  <Input
                    {...register(`lines.${i}.unit_price`)}
                    inputMode="decimal"
                    placeholder="0,00"
                    aria-invalid={!!lineErrors?.unit_price || undefined}
                    className="money text-right"
                  />
                </label>
                {anyDiscount && (
                  <label className="flex flex-col gap-1">
                    <span className="text-xs text-muted lg:sr-only">Discount %</span>
                    <Input
                      {...register(`lines.${i}.discount_pct`)}
                      inputMode="decimal"
                      placeholder="0"
                      aria-invalid={!!lineErrors?.discount_pct || undefined}
                      className="money text-right"
                    />
                  </label>
                )}
                <div className="col-span-2 flex items-center justify-between gap-2 lg:col-span-1 lg:block lg:pt-2.5 lg:text-right">
                  <span className="text-xs text-muted lg:hidden">Amount{vatRegistered ? " excl. VAT" : ""}</span>
                  <span className="money text-sm font-semibold">{amount ? formatZAR(amount) : "—"}</span>
                </div>
                <div className="col-span-2 flex items-center justify-between gap-1 border-t border-border pt-2 lg:col-span-1 lg:block lg:border-0 lg:pt-0">
                  {vatRegistered && (
                    <Controller
                      control={control}
                      name={`lines.${i}.vat_applicable`}
                      render={({ field: f }) => (
                        <label className="flex items-center gap-2 text-[13px] text-foreground-secondary lg:hidden">
                          <Switch checked={f.value} onCheckedChange={f.onChange} />
                          VAT
                        </label>
                      )}
                    />
                  )}
                  <div className="ml-auto flex lg:ml-0">
                    <Button type="button" variant="ghost" size="icon" className="lg:hidden" disabled={i === 0} onClick={() => move(i, i - 1)} aria-label={`Move line ${i + 1} up`}>
                      <ArrowUp />
                    </Button>
                    <Button type="button" variant="ghost" size="icon" className="lg:hidden" disabled={i === fields.length - 1} onClick={() => move(i, i + 1)} aria-label={`Move line ${i + 1} down`}>
                      <ArrowDown />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      onClick={() => remove(i)}
                      aria-label={`Remove line ${i + 1}`}
                      className="text-muted hover:bg-danger-soft hover:text-danger-text lg:size-9"
                    >
                      <Trash2 />
                    </Button>
                  </div>
                </div>
              </div>
              {(lineErrors?.qty || lineErrors?.unit_price || lineErrors?.discount_pct) && (
                <FieldError>
                  {[lineErrors.qty?.message, lineErrors.unit_price?.message, lineErrors.discount_pct?.message]
                    .filter(Boolean)
                    .join(" · ")}
                </FieldError>
              )}
              {/* Desktop: VAT toggle and unit under the description */}
              <div className="mt-1.5 hidden items-center gap-4 pl-1 lg:flex">
                {vatRegistered && (
                  <Controller
                    control={control}
                    name={`lines.${i}.vat_applicable`}
                    render={({ field: f }) => (
                      <label className="flex items-center gap-2 text-xs text-foreground-secondary">
                        <Switch checked={f.value} onCheckedChange={f.onChange} className="h-5 w-9 [&>span]:size-4 [&>span]:data-[state=checked]:translate-x-4" />
                        VAT 15%
                      </label>
                    )}
                  />
                )}
                <label className="flex items-center gap-2 text-xs text-foreground-secondary">
                  Unit
                  <input
                    {...register(`lines.${i}.unit`)}
                    placeholder="each"
                    className="h-7 w-20 rounded-md border border-border bg-surface px-2 text-xs"
                  />
                </label>
              </div>
            </li>
          );
        })}
      </ol>

      <div className="mt-3 flex flex-wrap gap-2">
        <Button type="button" variant="secondary" onClick={() => append(newLine())}>
          <Plus aria-hidden /> Add line
        </Button>
        {!anyDiscount && (
          <Button type="button" variant="ghost" onClick={() => setShowDiscount(true)}>
            <Percent aria-hidden /> Add discount
          </Button>
        )}
      </div>
      {errors.lines?.root?.message && <FieldError>{errors.lines.root.message}</FieldError>}
    </div>
  );
}

function FieldError({ children }: { children: React.ReactNode }) {
  return (
    <p role="alert" className="mt-1 text-[13px] text-danger-text">
      {children}
    </p>
  );
}

function DescriptionWithProducts({
  index,
  register,
  setValue,
  vatRegistered,
  invalid,
}: {
  index: number;
  register: UseFormRegister<DocumentFormValues>;
  setValue: UseFormSetValue<DocumentFormValues>;
  vatRegistered: boolean;
  invalid: boolean;
}) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const q = useDebounced(text.trim(), 200);

  const products = useQuery({
    queryKey: queryKeys.productList({ q, status: "active", limit: 6 }),
    queryFn: () => api.products.list({ q, status: "active", limit: 6 }),
    enabled: open && q.length >= 1,
  });
  const items = products.data?.items ?? [];
  const showList = open && q.length >= 1 && items.length > 0;

  const pick = (p: Product) => {
    const opts = { shouldDirty: true, shouldValidate: true };
    setValue(`lines.${index}.product_id`, p.id, opts);
    setValue(`lines.${index}.description`, p.description ? `${p.name}\n${p.description}` : p.name, opts);
    setValue(`lines.${index}.unit_price`, p.unit_price.replace(".", ","), opts);
    setValue(`lines.${index}.unit`, p.unit === "each" ? "" : p.unit, opts);
    setValue(`lines.${index}.vat_applicable`, vatRegistered ? p.vat_applicable : true, opts);
    setOpen(false);
  };

  const field = register(`lines.${index}.description`, {
    onChange: (e: React.ChangeEvent<HTMLTextAreaElement>) => {
      setText(e.target.value);
      setOpen(true);
      setActive(0);
      // Edited by hand: no longer tied to the saved product.
      setValue(`lines.${index}.product_id`, null);
    },
    onBlur: () => setTimeout(() => setOpen(false), 150),
  });

  return (
    <div className="relative">
      <label className="sr-only" htmlFor={`${listId}-input`}>
        Line {index + 1} description
      </label>
      <Textarea
        {...field}
        id={`${listId}-input`}
        rows={1}
        placeholder="Type a product, or describe the work"
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showList ? `${listId}-${active}` : undefined}
        aria-invalid={invalid || undefined}
        onKeyDown={(e) => {
          if (!showList) return;
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => (a + 1) % items.length);
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => (a - 1 + items.length) % items.length);
          } else if (e.key === "Enter") {
            e.preventDefault();
            const p = items[active];
            if (p) pick(p);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
        className="field-sizing-content min-h-11 resize-none py-2.5 sm:min-h-10 sm:py-2"
      />
      {showList && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Saved products"
          className="absolute inset-x-0 top-full z-30 mt-1.5 rounded-xl border border-border bg-surface p-1.5 shadow-overlay"
        >
          {items.map((p, i) => (
            <li
              key={p.id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(p)}
              onMouseEnter={() => setActive(i)}
              className={cn("flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm", i === active && "bg-primary-soft")}
            >
              <Package className="size-4 shrink-0 text-muted" aria-hidden />
              <span className="min-w-0 flex-1 truncate">{p.name}</span>
              <span className="money shrink-0 text-xs text-foreground-secondary">
                {formatZAR(p.unit_price)}
                {p.unit !== "each" && ` / ${p.unit}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
