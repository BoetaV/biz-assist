"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Loader2, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { useSession } from "@/components/layout/AppShell";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field, fieldA11y } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatZAR, parseMoneyInput } from "@/lib/format";
import {
  emptyProductForm,
  productFormSchema,
  toProductForm,
  toProductPayload,
  type Product,
  type ProductFormValues,
} from "@/lib/schemas";

/** "100.00" -> "115.00", in integer cents (no float rounding). */
function addVat(amount: string): string {
  const cents = (BigInt(amount.replace(".", "")) * 115n + 50n) / 100n;
  const str = cents.toString().padStart(3, "0");
  return `${str.slice(0, -2)}.${str.slice(-2)}`;
}

const UNITS = ["each", "hour", "day", "job", "month", "m", "m²", "kg", "litre", "box"];

export function ProductFormPanel({
  open,
  onOpenChange,
  product,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  product?: Product;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const { business } = useSession();
  const isAdmin = business.role === "owner" || business.role === "admin";
  const [serverError, setServerError] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const form = useForm<ProductFormValues>({
    resolver: zodResolver(productFormSchema),
    defaultValues: emptyProductForm,
    mode: "onTouched",
  });
  const { register, control, handleSubmit, reset, watch, formState } = form;
  const errors = formState.errors;
  const price = parseMoneyInput(watch("unit_price") ?? "");
  const vatApplicable = watch("vat_applicable");

  useEffect(() => {
    if (open) {
      reset(product ? toProductForm(product) : emptyProductForm);
      setServerError(null);
    }
  }, [open, product, reset]);

  const done = (message: string) => {
    void qc.invalidateQueries({ queryKey: queryKeys.products });
    toast(message);
    onOpenChange(false);
  };
  const fail = (err: unknown) =>
    setServerError(err instanceof ApiError ? err.userMessage : "Couldn't save. Check your connection.");

  const save = useMutation({
    mutationFn: (v: ProductFormValues) =>
      product ? api.products.update(product.id, toProductPayload(v)) : api.products.create(toProductPayload(v)),
    onSuccess: (p) => done(product ? "Product updated" : `${p.name} added`),
    onError: fail,
  });
  const toggleArchive = useMutation({
    mutationFn: () => api.products.update(product!.id, { active: !product!.active }),
    onSuccess: (p) => done(p.active ? `${p.name} restored` : `${p.name} archived`),
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: () => api.products.remove(product!.id),
    onSuccess: () => {
      setDeleteOpen(false);
      done("Product deleted");
    },
    onError: (err) => {
      setDeleteOpen(false);
      fail(err);
    },
  });

  const formId = "product-form";
  const vatShown = business.vat_registered && vatApplicable && price !== null;

  return (
    <>
      <SlideOver
        open={open}
        onOpenChange={onOpenChange}
        title={product ? "Edit product" : "New product or service"}
        description={product ? product.name : "Saved items make quoting and invoicing quick."}
        footer={
          <>
            {product && (
              <div className="mr-auto flex gap-1">
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => toggleArchive.mutate()}
                  disabled={toggleArchive.isPending}
                  aria-label={product.active ? "Archive product" : "Restore product"}
                  title={product.active ? "Archive" : "Restore"}
                >
                  {product.active ? <Archive /> : <ArchiveRestore />}
                </Button>
                {isAdmin && (
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => setDeleteOpen(true)}
                    aria-label="Delete product"
                    title="Delete"
                    className="text-danger-text hover:bg-danger-soft hover:text-danger-text"
                  >
                    <Trash2 />
                  </Button>
                )}
              </div>
            )}
            <Button variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" form={formId} disabled={save.isPending}>
              {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
              {product ? "Save" : "Add product"}
            </Button>
          </>
        }
      >
        <form id={formId} onSubmit={(e) => {
            // This panel renders in a portal, but React still bubbles submit events up the
            // component tree: without this, saving here would also submit a surrounding form
            // (e.g. the invoice editor this panel was opened from).
            e.stopPropagation();
            void handleSubmit((v) => save.mutate(v))(e);
          }} className="flex flex-col gap-4" noValidate>
          {product && !product.active && (
            <p className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning-text">
              Archived: hidden when creating quotes and invoices.
            </p>
          )}
          <Field label="Name" htmlFor="p-name" error={errors.name?.message} hint="As it should appear on quotes and invoices.">
            <Input {...register("name")} {...fieldA11y("p-name", errors.name?.message)} placeholder="Geyser installation" />
          </Field>
          <Field label="Description" htmlFor="p-desc" optional error={errors.description?.message}>
            <Textarea {...register("description")} {...fieldA11y("p-desc", errors.description?.message)} rows={3} placeholder="150L, includes labour and fittings" />
          </Field>
          <div className="grid grid-cols-[1fr_auto] gap-4">
            <Field
              label="Price (excl. VAT)"
              htmlFor="p-price"
              error={errors.unit_price?.message}
              hint={
                vatShown
                  ? `${formatZAR(price!)} + VAT = ${formatZAR(addVat(price!))}`
                  : undefined
              }
            >
              <div className="relative">
                <span className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-sm text-muted">R</span>
                <Input
                  {...register("unit_price")}
                  {...fieldA11y("p-price", errors.unit_price?.message)}
                  inputMode="decimal"
                  placeholder="0,00"
                  className="money pl-8"
                />
              </div>
            </Field>
            <Field label="Unit" htmlFor="p-unit" error={errors.unit?.message}>
              <Input {...register("unit")} {...fieldA11y("p-unit", errors.unit?.message)} list="p-units" className="w-28" />
              <datalist id="p-units">
                {UNITS.map((u) => (
                  <option key={u} value={u} />
                ))}
              </datalist>
            </Field>
          </div>

          <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-surface-muted p-4">
            <div>
              <label htmlFor="p-vat" className="text-sm font-medium text-foreground">
                VAT applies
              </label>
              <p className="mt-0.5 text-[13px] text-muted">
                {business.vat_registered
                  ? "Switch off for zero-rated or exempt items."
                  : "Your business isn't VAT registered, so no VAT is added for now."}
              </p>
            </div>
            <Controller
              control={control}
              name="vat_applicable"
              render={({ field }) => <Switch id="p-vat" checked={field.value} onCheckedChange={field.onChange} />}
            />
          </div>

          {serverError && (
            <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
              {serverError}
            </p>
          )}
        </form>
      </SlideOver>

      {product && (
        <ConfirmDialog
          open={deleteOpen}
          onOpenChange={setDeleteOpen}
          title={`Delete ${product.name}?`}
          description="It's removed from your product list. To keep it on record but hide it, archive it instead."
          confirmLabel="Delete"
          onConfirm={() => remove.mutate()}
          pending={remove.isPending}
        />
      )}
    </>
  );
}
