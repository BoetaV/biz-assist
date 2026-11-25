"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CreditCard, Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import type { PaymentProvider, PaymentSettings } from "@/lib/schemas";
import { cn } from "@/lib/utils";

const NAMES: Record<PaymentProvider, string> = { yoco: "Yoco", payfast: "PayFast" };

function ModeBadge({ mode }: { mode: string }) {
  return (
    <span
      className={cn(
        "rounded-full px-2 py-0.5 text-[11px] font-semibold",
        mode === "live" ? "bg-success-soft text-success-text" : "bg-warning-soft text-warning-text",
      )}
    >
      {mode === "live" ? "Live" : "Test mode"}
    </span>
  );
}

/**
 * Online payments: the business connects its *own* Yoco or PayFast account, so customers'
 * money goes straight to the business. Keys are stored encrypted on the server.
 */
export function PaymentsSettingsCard({ canEdit }: { canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const settings = useQuery({ queryKey: queryKeys.paymentSettings, queryFn: api.payments.settings });
  const [adding, setAdding] = useState<PaymentProvider | null>(null);
  const [removing, setRemoving] = useState<PaymentProvider | null>(null);

  const done = (s: PaymentSettings, message: string) => {
    qc.setQueryData(queryKeys.paymentSettings, s);
    void qc.invalidateQueries({ queryKey: ["invoices"] });
    setAdding(null);
    toast(message);
  };
  const err = (e: unknown) => toast(e instanceof ApiError ? e.userMessage : "Something went wrong", "error");

  const disconnect = useMutation({
    mutationFn: (p: PaymentProvider) => api.payments.disconnect(p),
    onSuccess: (s, p) => {
      setRemoving(null);
      done(s, `${NAMES[p]} disconnected`);
    },
    onError: err,
  });
  const prefer = useMutation({
    mutationFn: (p: PaymentProvider) => api.payments.setPreferred(p),
    onSuccess: (s, p) => done(s, `Pay now uses ${NAMES[p]}`),
    onError: err,
  });

  const s = settings.data;
  const connected = new Set(s?.accounts.map((a) => a.provider));
  const available = (["yoco", "payfast"] as const).filter((p) => !connected.has(p));

  return (
    <Card>
      <CardHeader
        title="Online payments"
        description="Customers tap Pay now on the invoice (or the WhatsApp link) and pay by card or instant EFT. Payments are recorded on the invoice automatically."
        action={<CreditCard className="size-5 text-muted" aria-hidden />}
      />
      <CardBody className="flex flex-col gap-4">
        {settings.isLoading ? (
          <div className="h-16 animate-pulse rounded-xl bg-surface-muted" />
        ) : (
          <>
            {s?.accounts.length ? (
              <ul className="flex flex-col gap-2">
                {s.accounts.map((a) => (
                  <li key={a.provider} className="flex flex-wrap items-center gap-3 rounded-xl border border-border p-3">
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2 font-medium">
                        {NAMES[a.provider]} <ModeBadge mode={a.mode} />
                        {s.preferred === a.provider && s.accounts.length > 1 && (
                          <span className="rounded-full bg-primary-soft px-2 py-0.5 text-[11px] font-semibold text-primary-strong">
                            Used for Pay now
                          </span>
                        )}
                      </span>
                      <span className="block truncate text-xs text-muted">{a.label}</span>
                    </span>
                    {canEdit && s.accounts.length > 1 && s.preferred !== a.provider && (
                      <Button size="sm" variant="ghost" onClick={() => prefer.mutate(a.provider)} disabled={prefer.isPending}>
                        Use for Pay now
                      </Button>
                    )}
                    {canEdit && (
                      <Button size="sm" variant="ghost" onClick={() => setRemoving(a.provider)}>
                        Disconnect
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">
                Not set up yet: invoices show your bank details for EFT only. Connect a payment provider to add a Pay now
                button.
              </p>
            )}

            {canEdit && adding === null && available.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {available.map((p) => (
                  <Button key={p} variant="outline" onClick={() => setAdding(p)}>
                    Connect {NAMES[p]}
                  </Button>
                ))}
              </div>
            )}
            {adding === "yoco" && <YocoForm onDone={(v) => done(v, "Yoco connected")} onCancel={() => setAdding(null)} />}
            {adding === "payfast" && (
              <PayFastForm onDone={(v) => done(v, "PayFast connected")} onCancel={() => setAdding(null)} />
            )}
            {!canEdit && <p className="text-xs text-muted">Only the owner or an admin can change payment settings.</p>}
          </>
        )}
      </CardBody>
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Disconnect ${removing ? NAMES[removing] : ""}?`}
        description="Pay now stops working with this provider straight away. Payments already received stay on your invoices."
        confirmLabel="Disconnect"
        onConfirm={() => removing && disconnect.mutate(removing)}
        pending={disconnect.isPending}
      />
    </Card>
  );
}

function YocoForm({ onDone, onCancel }: { onDone: (s: PaymentSettings) => void; onCancel: () => void }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => api.payments.connectYoco(key.trim()),
    onSuccess: onDone,
    onError: (e) => setError(e instanceof ApiError ? e.userMessage : "Couldn't connect Yoco"),
  });
  return (
    <form
      className="flex flex-col gap-3 rounded-xl bg-surface-muted p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (key.trim().length >= 8) save.mutate();
      }}
    >
      <p className="text-sm font-medium">Connect Yoco</p>
      <Field
        label="Secret key"
        htmlFor="yoco-key"
        hint="In the Yoco App, open the Checkout API integration page and copy a secret key. Start on the Test keys tab; live keys unlock once your website domain is verified with Yoco."
      >
        <Input id="yoco-key" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
      </Field>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" disabled={key.trim().length < 8 || save.isPending}>
          {save.isPending && <Loader2 className="animate-spin" aria-hidden />} Connect
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function PayFastForm({ onDone, onCancel }: { onDone: (s: PaymentSettings) => void; onCancel: () => void }) {
  const [merchantId, setMerchantId] = useState("");
  const [merchantKey, setMerchantKey] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [sandbox, setSandbox] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const valid = /^\d{5,12}$/.test(merchantId.trim()) && /^[A-Za-z0-9]{6,40}$/.test(merchantKey.trim());
  const save = useMutation({
    mutationFn: () =>
      api.payments.connectPayfast({
        merchant_id: merchantId.trim(),
        merchant_key: merchantKey.trim(),
        passphrase: passphrase.trim() || null,
        sandbox,
      }),
    onSuccess: onDone,
    onError: (e) => setError(e instanceof ApiError ? e.userMessage : "Couldn't connect PayFast"),
  });
  return (
    <form
      className="flex flex-col gap-3 rounded-xl bg-surface-muted p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) save.mutate();
      }}
    >
      <p className="text-sm font-medium">Connect PayFast</p>
      <p className="text-xs text-muted">Find these in your PayFast dashboard&apos;s integration settings. Set a passphrase there too, and copy it here.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Merchant ID" htmlFor="pf-id">
          <Input id="pf-id" inputMode="numeric" value={merchantId} onChange={(e) => setMerchantId(e.target.value)} />
        </Field>
        <Field label="Merchant key" htmlFor="pf-key">
          <Input id="pf-key" autoComplete="off" value={merchantKey} onChange={(e) => setMerchantKey(e.target.value)} />
        </Field>
      </div>
      <Field label="Passphrase" htmlFor="pf-pass" optional hint="Strongly recommended: it signs every payment.">
        <Input id="pf-pass" type="password" autoComplete="off" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} />
      </Field>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={sandbox} onChange={(e) => setSandbox(e.target.checked)} className="size-4 accent-[var(--primary-strong)]" />
        Sandbox (test) account
      </label>
      {error && (
        <p role="alert" className="text-sm text-danger-text">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" disabled={!valid || save.isPending}>
          {save.isPending && <Loader2 className="animate-spin" aria-hidden />} Connect
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
