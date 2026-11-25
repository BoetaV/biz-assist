"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { SlideOver } from "@/components/layout/SlideOver";
import { Button } from "@/components/ui/button";
import { Field, fieldA11y } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { TagInput } from "@/components/ui/TagInput";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatPhone, normalizePhone } from "@/lib/format";
import {
  customerFormSchema,
  emptyCustomerForm,
  toCustomerForm,
  toCustomerPayload,
  type Customer,
  type CustomerFormValues,
} from "@/lib/schemas";

/** Create (no `customer`) or edit a customer in a slide-over. */
export function CustomerFormPanel({
  open,
  onOpenChange,
  customer,
  onSaved,
  initialName,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  customer?: Customer;
  onSaved?: (c: Customer) => void;
  /** Pre-fill the name when creating, e.g. from what was typed in a search box. */
  initialName?: string;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [serverError, setServerError] = useState<string | null>(null);
  const tags = useQuery({ queryKey: queryKeys.customerTags, queryFn: api.customers.tags, enabled: open });

  const form = useForm<CustomerFormValues>({
    resolver: zodResolver(customerFormSchema),
    defaultValues: emptyCustomerForm,
    mode: "onTouched",
  });
  const { register, control, handleSubmit, reset, formState } = form;
  const errors = formState.errors;

  useEffect(() => {
    if (open) {
      reset(customer ? toCustomerForm(customer) : { ...emptyCustomerForm, name: initialName ?? "" });
      setServerError(null);
    }
  }, [open, customer, reset, initialName]);

  const save = useMutation({
    mutationFn: (v: CustomerFormValues) =>
      customer ? api.customers.update(customer.id, toCustomerPayload(v)) : api.customers.create(toCustomerPayload(v)),
    onSuccess: (saved) => {
      void qc.invalidateQueries({ queryKey: queryKeys.customers });
      qc.setQueryData(queryKeys.customer(saved.id), saved);
      toast(customer ? "Customer updated" : `${saved.name} added`);
      onOpenChange(false);
      onSaved?.(saved);
    },
    onError: (err) => setServerError(err instanceof ApiError ? err.userMessage : "Couldn't save. Check your connection."),
  });

  const formId = "customer-form";

  return (
    <SlideOver
      open={open}
      onOpenChange={onOpenChange}
      title={customer ? "Edit customer" : "New customer"}
      description={customer ? customer.name : "Only the name is required. Add the rest any time."}
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" form={formId} disabled={save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
            {customer ? "Save changes" : "Add customer"}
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
        <Field label="Customer or company name" htmlFor="c-name" error={errors.name?.message}>
          <Input {...register("name")} {...fieldA11y("c-name", errors.name?.message)} autoComplete="organization" />
        </Field>
        <Field label="Contact person" htmlFor="c-contact" optional error={errors.contact_person?.message}>
          <Input {...register("contact_person")} {...fieldA11y("c-contact", errors.contact_person?.message)} autoComplete="name" />
        </Field>
        <Field
          label="WhatsApp / mobile"
          htmlFor="c-phone"
          optional
          error={errors.phone_whatsapp?.message}
          hint="SA numbers like 082 123 4567; include +country code for others."
        >
          <Input
            {...register("phone_whatsapp", {
              // Show the number back in a familiar format once it's valid.
              onBlur: (e: React.FocusEvent<HTMLInputElement>) => {
                const e164 = normalizePhone(e.target.value);
                if (e164) form.setValue("phone_whatsapp", formatPhone(e164));
              },
            })}
            {...fieldA11y("c-phone", errors.phone_whatsapp?.message)}
            type="tel"
            inputMode="tel"
            autoComplete="tel"
          />
        </Field>
        <Field label="Email" htmlFor="c-email" optional error={errors.email?.message}>
          <Input {...register("email")} {...fieldA11y("c-email", errors.email?.message)} type="email" inputMode="email" autoComplete="email" />
        </Field>

        <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-surface-muted p-4">
          <div>
            <label htmlFor="c-optin" className="text-sm font-medium text-foreground">
              Agreed to WhatsApp messages
            </label>
            <p className="mt-0.5 text-[13px] text-muted">
              Only switch on if the customer has said yes (POPIA). Needed for reminders and updates on WhatsApp.
            </p>
          </div>
          <Controller
            control={control}
            name="whatsapp_opt_in"
            render={({ field }) => <Switch id="c-optin" checked={field.value} onCheckedChange={field.onChange} />}
          />
        </div>

        <Field label="Address" htmlFor="c-address" optional error={errors.address?.message}>
          <Textarea {...register("address")} {...fieldA11y("c-address", errors.address?.message)} rows={3} autoComplete="street-address" />
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="VAT number" htmlFor="c-vat" optional error={errors.vat_no?.message}>
            <Input {...register("vat_no")} {...fieldA11y("c-vat", errors.vat_no?.message)} inputMode="numeric" maxLength={12} />
          </Field>
          <Field label="Credit limit (R)" htmlFor="c-limit" optional error={errors.credit_limit?.message}>
            <Input {...register("credit_limit")} {...fieldA11y("c-limit", errors.credit_limit?.message)} inputMode="decimal" className="money" />
          </Field>
        </div>
        <Field label="Tags" htmlFor="c-tags" optional error={errors.tags?.message} hint="Press Enter or comma to add.">
          <Controller
            control={control}
            name="tags"
            render={({ field }) => (
              <TagInput id="c-tags" value={field.value} onChange={field.onChange} suggestions={tags.data ?? []} />
            )}
          />
        </Field>
        <Field label="Notes" htmlFor="c-notes" optional error={errors.notes?.message} hint="Only your team sees these.">
          <Textarea {...register("notes")} {...fieldA11y("c-notes", errors.notes?.message)} rows={3} />
        </Field>

        {serverError && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {serverError}
          </p>
        )}
      </form>
    </SlideOver>
  );
}
