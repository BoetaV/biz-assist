"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Field, fieldA11y } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";
import { newPasswordSchema, type NewPasswordValues } from "@/lib/schemas";

export default function ResetPasswordPage() {
  return (
    <Suspense>
      <ResetForm />
    </Suspense>
  );
}

function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const { register, handleSubmit, formState } = useForm<NewPasswordValues>({ resolver: zodResolver(newPasswordSchema) });
  const { errors } = formState;
  const reset = useMutation({
    mutationFn: (v: NewPasswordValues) => api.auth.resetPassword(token, v.password),
    // Full load: the new session cookie, and a fresh start for the app.
    onSuccess: () => window.location.assign("/dashboard"),
  });

  if (!token) {
    return (
      <>
        <h1 className="text-2xl font-semibold tracking-tight">This link is incomplete</h1>
        <p className="mt-2 text-sm text-foreground-secondary">
          Open the link from your email again, or ask for a new one.
        </p>
        <Link href="/forgot-password" className="mt-6 text-sm font-semibold text-primary-strong hover:underline">
          Send a new reset link
        </Link>
      </>
    );
  }

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Choose a new password</h1>
      <p className="mt-1.5 text-sm text-muted">You&apos;ll be signed in, and signed out everywhere else.</p>
      <form onSubmit={handleSubmit((v) => reset.mutate(v))} className="mt-8 flex flex-col gap-4" noValidate>
        <Field label="New password" htmlFor="password" error={errors.password?.message} hint="At least 8 characters">
          <Input {...register("password")} {...fieldA11y("password", errors.password?.message)} type="password" autoComplete="new-password" autoFocus />
        </Field>
        <Field label="Type it again" htmlFor="confirm" error={errors.confirm?.message}>
          <Input {...register("confirm")} {...fieldA11y("confirm", errors.confirm?.message)} type="password" autoComplete="new-password" />
        </Field>
        {reset.error && (
          <div role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {reset.error instanceof ApiError ? reset.error.userMessage : "Couldn't reach Biz-Assist. Check your connection."}{" "}
            <Link href="/forgot-password" className="font-semibold underline">
              Send a new link
            </Link>
          </div>
        )}
        <Button type="submit" size="lg" className="mt-2 w-full" disabled={reset.isPending}>
          {reset.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save and sign in
        </Button>
      </form>
    </>
  );
}
