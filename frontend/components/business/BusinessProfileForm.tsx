"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, ImagePlus, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm, type FieldPath } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field, fieldA11y } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { ApiError, api, queryKeys, setActiveBusinessId } from "@/lib/api";
import {
  businessFormSchema,
  emptyBusinessForm,
  toBusinessForm,
  toBusinessPayload,
  type Business,
  type BusinessFormValues,
} from "@/lib/schemas";
import { cn } from "@/lib/utils";

type Step = { id: string; title: string; description: string; fields: FieldPath<BusinessFormValues>[] };

const STEPS: Step[] = [
  {
    id: "details",
    title: "Your business",
    description: "As it should appear on quotes and invoices.",
    fields: ["name", "trading_name", "reg_no", "address", "email", "phone"],
  },
  {
    id: "tax",
    title: "VAT & payment terms",
    description: "VAT (15%) is only added if you're registered with SARS.",
    fields: ["vat_registered", "vat_no", "payment_terms_days"],
  },
  {
    id: "bank",
    title: "Banking details",
    description: "Printed on invoices so customers can pay by EFT. You can add these later.",
    fields: ["bank_name", "account_holder", "account_number", "branch_code", "account_type"],
  },
  {
    id: "brand",
    title: "Branding",
    description: "Your logo and colour on every document you send.",
    fields: ["brand_color", "invoice_prefix", "quote_prefix"],
  },
];

const LOGO_TYPES = "image/png,image/jpeg,image/webp";

/**
 * Business profile. `mode="create"` is the onboarding wizard (one step at a time, works
 * one-handed on a phone); `mode="edit"` shows every section on the settings page.
 */
export function BusinessProfileForm({ mode, business }: { mode: "create" | "edit"; business?: Business }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [logoPreview, setLogoPreview] = useState<string | null>(business?.logo_url ?? null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  // Set once POST /businesses succeeds, so a retry after a failed logo upload updates the
  // business we just made instead of creating a second one.
  const [createdId, setCreatedId] = useState<string | null>(null);

  const form = useForm<BusinessFormValues>({
    resolver: zodResolver(businessFormSchema),
    defaultValues: business ? toBusinessForm(business) : emptyBusinessForm,
    mode: "onTouched",
  });
  const { register, control, handleSubmit, trigger, watch, setValue, formState } = form;
  const errors = formState.errors;
  const vatRegistered = watch("vat_registered");
  const brandColor = watch("brand_color");

  const save = useMutation({
    mutationFn: async (values: BusinessFormValues) => {
      const payload = toBusinessPayload(values);
      let result: Business;
      if (mode === "create" && !createdId) {
        result = await api.business.create(payload);
        setActiveBusinessId(result.id);
        setCreatedId(result.id);
      } else {
        result = await api.business.update(payload);
      }
      if (logoFile) result = await api.business.uploadLogo(logoFile);
      return result;
    },
    onSuccess: async () => {
      setServerError(null);
      await qc.invalidateQueries({ queryKey: queryKeys.me });
      await qc.invalidateQueries({ queryKey: ["business"] });
      if (mode === "create") router.replace("/dashboard");
      else {
        setLogoFile(null);
        setSaved(true);
        setTimeout(() => setSaved(false), 2500);
      }
    },
    onError: (err) => setServerError(err instanceof ApiError ? err.userMessage : "Couldn't save. Check your connection and try again."),
  });

  const onSubmit = handleSubmit((values) => save.mutate(values));

  const next = async () => {
    const current = STEPS[step];
    if (current && (await trigger(current.fields))) setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };

  const skipBank = () => {
    for (const f of ["bank_name", "account_holder", "account_number", "branch_code"] as const) {
      setValue(f, "", { shouldValidate: false });
    }
    form.clearErrors();
    setStep((s) => s + 1);
  };

  const pickLogo = (file: File | undefined) => {
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      setServerError("Logo must be 2 MB or less");
      return;
    }
    setServerError(null);
    setLogoFile(file);
    setLogoPreview(URL.createObjectURL(file));
  };

  const sections: Record<string, React.ReactNode> = {
    details: (
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Registered name" htmlFor="name" error={errors.name?.message} className="sm:col-span-2">
          <Input {...register("name")} {...fieldA11y("name", errors.name?.message)} autoComplete="organization" placeholder="Mokoena Plumbing (Pty) Ltd" />
        </Field>
        <Field label="Trading name" htmlFor="trading_name" optional error={errors.trading_name?.message}>
          <Input {...register("trading_name")} {...fieldA11y("trading_name", errors.trading_name?.message)} placeholder="Mokoena Plumbing" />
        </Field>
        <Field label="Company reg. no." htmlFor="reg_no" optional error={errors.reg_no?.message}>
          <Input {...register("reg_no")} {...fieldA11y("reg_no", errors.reg_no?.message)} placeholder="2019/123456/07" />
        </Field>
        <Field label="Address" htmlFor="address" optional hint="Required on tax invoices if you're VAT registered." error={errors.address?.message} className="sm:col-span-2">
          <Textarea {...register("address")} {...fieldA11y("address", errors.address?.message)} rows={3} autoComplete="street-address" placeholder={"12 Long Street\nCape Town\n8001"} />
        </Field>
        <Field label="Business email" htmlFor="email" optional error={errors.email?.message}>
          <Input {...register("email")} {...fieldA11y("email", errors.email?.message)} type="email" inputMode="email" autoComplete="email" />
        </Field>
        <Field label="Phone" htmlFor="phone" optional error={errors.phone?.message}>
          <Input {...register("phone")} {...fieldA11y("phone", errors.phone?.message)} type="tel" inputMode="tel" autoComplete="tel" placeholder="082 123 4567" />
        </Field>
      </div>
    ),
    tax: (
      <div className="grid gap-5">
        <div className="flex items-start justify-between gap-4 rounded-xl border border-border bg-surface-muted p-4">
          <div>
            <label htmlFor="vat_registered" className="text-sm font-medium text-foreground">
              VAT registered
            </label>
            <p className="mt-0.5 text-[13px] text-muted">Adds 15% VAT and prints &quot;Tax Invoice&quot; on invoices.</p>
          </div>
          <Controller
            control={control}
            name="vat_registered"
            render={({ field }) => (
              <Switch id="vat_registered" checked={field.value} onCheckedChange={field.onChange} onBlur={field.onBlur} />
            )}
          />
        </div>
        {vatRegistered && (
          <Field label="VAT number" htmlFor="vat_no" error={errors.vat_no?.message} hint="10 digits, starts with 4">
            <Input {...register("vat_no")} {...fieldA11y("vat_no", errors.vat_no?.message)} inputMode="numeric" maxLength={10} placeholder="4123456789" />
          </Field>
        )}
        <Field label="Payment terms (days)" htmlFor="payment_terms_days" error={errors.payment_terms_days?.message} hint="Default due date on new invoices. 0 = due on receipt.">
          <Input
            {...register("payment_terms_days", { valueAsNumber: true })}
            {...fieldA11y("payment_terms_days", errors.payment_terms_days?.message)}
            type="number"
            inputMode="numeric"
            min={0}
            max={365}
            className="max-w-32"
          />
        </Field>
      </div>
    ),
    bank: (
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Bank" htmlFor="bank_name" error={errors.bank_name?.message}>
          <Input {...register("bank_name")} {...fieldA11y("bank_name", errors.bank_name?.message)} list="sa-banks" placeholder="FNB" />
          <datalist id="sa-banks">
            {["ABSA", "Capitec", "FNB", "Nedbank", "Standard Bank", "Investec", "TymeBank", "Discovery Bank", "African Bank"].map((b) => (
              <option key={b} value={b} />
            ))}
          </datalist>
        </Field>
        <Field label="Account holder" htmlFor="account_holder" error={errors.account_holder?.message}>
          <Input {...register("account_holder")} {...fieldA11y("account_holder", errors.account_holder?.message)} />
        </Field>
        <Field label="Account number" htmlFor="account_number" error={errors.account_number?.message}>
          <Input {...register("account_number")} {...fieldA11y("account_number", errors.account_number?.message)} inputMode="numeric" autoComplete="off" />
        </Field>
        <Field label="Branch code" htmlFor="branch_code" error={errors.branch_code?.message}>
          <Input {...register("branch_code")} {...fieldA11y("branch_code", errors.branch_code?.message)} inputMode="numeric" maxLength={6} placeholder="250655" />
        </Field>
        <Field label="Account type" htmlFor="account_type" error={errors.account_type?.message}>
          <Input {...register("account_type")} {...fieldA11y("account_type", errors.account_type?.message)} list="account-types" />
          <datalist id="account-types">
            <option value="Current" />
            <option value="Cheque" />
            <option value="Savings" />
            <option value="Business" />
          </datalist>
        </Field>
      </div>
    ),
    brand: (
      <div className="grid gap-5">
        <div className="flex items-center gap-4">
          <div className="grid size-20 shrink-0 place-items-center overflow-hidden rounded-2xl border border-dashed border-border bg-surface-muted">
            {logoPreview ? (
              // eslint-disable-next-line @next/next/no-img-element -- local blob preview / uploaded logo
              <img src={logoPreview} alt="Logo preview" className="size-full object-contain p-1.5" />
            ) : (
              <ImagePlus className="size-7 text-muted" aria-hidden />
            )}
          </div>
          <div>
            <label className="inline-flex cursor-pointer">
              <span className="sr-only">Upload logo</span>
              <input type="file" accept={LOGO_TYPES} className="peer sr-only" onChange={(e) => pickLogo(e.target.files?.[0])} />
              <span className="inline-flex h-10 items-center rounded-xl border border-border bg-surface px-4 text-sm font-semibold text-foreground peer-focus-visible:outline-2 peer-focus-visible:outline-primary hover:bg-surface-muted">
                {logoPreview ? "Change logo" : "Upload logo"}
              </span>
            </label>
            <p className="mt-1.5 text-[13px] text-muted">PNG, JPG or WebP, up to 2 MB.</p>
          </div>
        </div>
        <Field label="Brand colour" htmlFor="brand_color" error={errors.brand_color?.message} hint="Used for headings and totals on your PDFs.">
          <div className="flex items-center gap-3">
            <Input {...register("brand_color")} type="color" id="brand_color" className="h-11 w-16 cursor-pointer p-1" />
            <span className="money text-sm text-foreground-secondary uppercase">{brandColor}</span>
          </div>
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Invoice prefix" htmlFor="invoice_prefix" error={errors.invoice_prefix?.message} hint={`e.g. ${watch("invoice_prefix") || "INV"}-000001`}>
            <Input {...register("invoice_prefix", { setValueAs: (v: string) => v.toUpperCase() })} {...fieldA11y("invoice_prefix", errors.invoice_prefix?.message)} maxLength={6} className="uppercase" />
          </Field>
          <Field label="Quote prefix" htmlFor="quote_prefix" error={errors.quote_prefix?.message} hint={`e.g. ${watch("quote_prefix") || "QUO"}-000001`}>
            <Input {...register("quote_prefix", { setValueAs: (v: string) => v.toUpperCase() })} {...fieldA11y("quote_prefix", errors.quote_prefix?.message)} maxLength={6} className="uppercase" />
          </Field>
        </div>
      </div>
    ),
  };

  const errorBanner = serverError && (
    <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
      {serverError}
    </p>
  );

  if (mode === "edit") {
    return (
      <form onSubmit={onSubmit} className="flex flex-col gap-5" noValidate>
        {STEPS.map((s) => (
          <Card key={s.id}>
            <CardHeader title={s.title} description={s.description} />
            <CardBody>{sections[s.id]}</CardBody>
          </Card>
        ))}
        {errorBanner}
        <div className="sticky bottom-20 z-10 flex items-center justify-end gap-3 md:bottom-4">
          {saved && (
            <span role="status" className="flex items-center gap-1.5 text-sm font-medium text-success-text">
              <Check className="size-4" aria-hidden /> Saved
            </span>
          )}
          <Button type="submit" size="lg" disabled={save.isPending || (!formState.isDirty && !logoFile)} className="shadow-overlay">
            {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
            Save changes
          </Button>
        </div>
      </form>
    );
  }

  const current = STEPS[step]!;
  const last = step === STEPS.length - 1;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (last) void onSubmit(e);
        else void next();
      }}
      noValidate
    >
      <ol className="mb-6 flex gap-1.5" aria-label="Progress">
        {STEPS.map((s, i) => (
          <li key={s.id} className="flex-1">
            <span className={cn("block h-1.5 rounded-full", i <= step ? "bg-primary-strong" : "bg-border")} />
            <span className="sr-only">
              {s.title}
              {i < step ? " (done)" : i === step ? " (current)" : ""}
            </span>
          </li>
        ))}
      </ol>
      <p className="text-xs font-semibold tracking-wider text-muted uppercase">
        Step {step + 1} of {STEPS.length}
      </p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight">{current.title}</h1>
      <p className="mt-1 mb-6 text-sm text-muted">{current.description}</p>

      {sections[current.id]}

      {errorBanner && <div className="mt-5">{errorBanner}</div>}

      <div className="mt-8 flex items-center justify-between gap-3">
        {step > 0 ? (
          <Button type="button" variant="ghost" onClick={() => setStep((s) => s - 1)}>
            <ArrowLeft aria-hidden /> Back
          </Button>
        ) : (
          <span />
        )}
        <div className="flex items-center gap-2">
          {current.id === "bank" && (
            <Button type="button" variant="ghost" onClick={skipBank}>
              Skip for now
            </Button>
          )}
          <Button type="submit" size="lg" disabled={save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" aria-hidden />}
            {last ? "Finish setup" : "Continue"}
            {!last && <ArrowRight aria-hidden />}
          </Button>
        </div>
      </div>
    </form>
  );
}
