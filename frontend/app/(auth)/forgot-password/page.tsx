"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2, MailCheck } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const send = useMutation({ mutationFn: () => api.auth.forgotPassword(email.trim()) });

  if (send.isSuccess) {
    return (
      <>
        <span className="grid size-12 place-items-center rounded-2xl bg-primary-soft text-primary-strong">
          <MailCheck className="size-6" aria-hidden />
        </span>
        <h1 className="mt-4 text-2xl font-semibold tracking-tight">Check your email</h1>
        <p className="mt-2 text-sm text-foreground-secondary">
          If <strong className="text-foreground">{email.trim()}</strong> has a Biz-Assist account, we&apos;ve sent it a
          link to choose a new password. The link works for one hour.
        </p>
        <p className="mt-4 text-sm text-muted">Nothing arrived after a few minutes? Check your spam folder, or try again.</p>
        <div className="mt-8 flex flex-col gap-2">
          <Button variant="outline" onClick={() => send.reset()}>
            Try again
          </Button>
          <Link href="/login" className="text-center text-sm font-semibold text-primary-strong hover:underline">
            Back to sign in
          </Link>
        </div>
      </>
    );
  }

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Forgot your password?</h1>
      <p className="mt-1.5 text-sm text-muted">Enter your email and we&apos;ll send you a link to choose a new one.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate();
        }}
        className="mt-8 flex flex-col gap-4"
      >
        <Field label="Email" htmlFor="email">
          <Input
            id="email"
            type="email"
            inputMode="email"
            autoComplete="email"
            autoFocus
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </Field>
        {send.error && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {send.error instanceof ApiError ? send.error.userMessage : "Couldn't reach Biz-Assist. Check your connection."}
          </p>
        )}
        <Button type="submit" size="lg" className="mt-2 w-full" disabled={send.isPending || !email.trim()}>
          {send.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Send reset link
        </Button>
      </form>
      <p className="mt-8 text-center text-sm text-muted">
        Remembered it?{" "}
        <Link href="/login" className="font-semibold text-primary-strong hover:underline">
          Sign in
        </Link>
      </p>
    </>
  );
}
