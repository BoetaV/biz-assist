"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api";

/** The signed-in person's own login: who they are, and changing their password. */
export function AccountCard() {
  const { me } = useSession();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const mismatch = confirm.length > 0 && confirm !== next;
  const tooShort = next.length > 0 && next.length < 8;

  const change = useMutation({
    mutationFn: () => api.auth.changePassword(current, next),
    onSuccess: () => {
      setOpen(false);
      setCurrent("");
      setNext("");
      setConfirm("");
      toast("Password changed. You've been signed out on your other devices.");
    },
  });

  return (
    <Card>
      <CardHeader
        title="Your account"
        description={`Signed in as ${me.user.name} (${me.user.email})`}
        action={
          !open && (
            <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
              Change password
            </Button>
          )
        }
      />
      {open ? (
        <CardBody>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!mismatch && !tooShort) change.mutate();
            }}
            className="flex flex-col gap-4 sm:max-w-sm"
          >
            <Field label="Current password" htmlFor="pw-current">
              <Input id="pw-current" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
            </Field>
            <Field label="New password" htmlFor="pw-new" hint="At least 8 characters" error={tooShort ? "At least 8 characters" : undefined}>
              <Input id="pw-new" type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} />
            </Field>
            <Field label="Type it again" htmlFor="pw-confirm" error={mismatch ? "The passwords don't match" : undefined}>
              <Input id="pw-confirm" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            </Field>
            {change.error && (
              <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
                {change.error instanceof ApiError ? change.error.userMessage : "Couldn't change your password."}
              </p>
            )}
            <div className="flex gap-2">
              <Button type="submit" disabled={change.isPending || !current || !next || mismatch || tooShort}>
                {change.isPending && <Loader2 className="animate-spin" aria-hidden />}
                Save new password
              </Button>
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </CardBody>
      ) : (
        <div className="pb-5" />
      )}
    </Card>
  );
}
