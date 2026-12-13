"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Field, fieldA11y } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";
import { registerSchema, type RegisterValues } from "@/lib/schemas";

export default function RegisterPage() {
  return (
    <Suspense>
      <RegisterForm />
    </Suspense>
  );
}

function RegisterForm() {
  const router = useRouter();
  const params = useSearchParams();
  // Coming from a team invitation: back there afterwards, not to onboarding.
  const nextParam = params.get("next");
  const next = nextParam && nextParam.startsWith("/") && !nextParam.startsWith("//") ? nextParam : null;
  const { register, handleSubmit, formState } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { email: params.get("email") ?? "" },
  });
  const { errors } = formState;

  const signup = useMutation({
    mutationFn: api.auth.register,
    onSuccess: () => router.replace(next ?? "/onboarding"),
  });

  // Invited team members may always join; the server checks their invitation.
  const invited = next?.startsWith("/invite/") ?? false;
  const signups = useQuery({ queryKey: ["signups"], queryFn: api.auth.signupsOpen, enabled: !invited, retry: 1 });

  if (!invited && signups.isPending) {
    return <div className="h-64 animate-pulse rounded-2xl bg-surface-muted" aria-busy aria-label="Loading" />;
  }
  if (!invited && signups.data?.open === false) {
    return (
      <>
        <h1 className="text-2xl font-semibold tracking-tight">We&apos;re not open just yet</h1>
        <p className="mt-2 text-sm text-foreground-secondary">
          Biz-Assist isn&apos;t taking new accounts at the moment. Please check back soon.
        </p>
        <p className="mt-8 text-sm text-muted">
          Already have an account?{" "}
          <Link href="/login" className="font-semibold text-primary-strong hover:underline">
            Sign in
          </Link>
        </p>
      </>
    );
  }

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
      <p className="mt-1.5 text-sm text-muted">Free to start. No card needed.</p>

      <form onSubmit={handleSubmit((v) => signup.mutate(v))} className="mt-8 flex flex-col gap-4" noValidate>
        <Field label="Your name" htmlFor="name" error={errors.name?.message}>
          <Input {...register("name")} {...fieldA11y("name", errors.name?.message)} autoComplete="name" autoFocus />
        </Field>
        <Field label="Email" htmlFor="email" error={errors.email?.message}>
          <Input {...register("email")} {...fieldA11y("email", errors.email?.message)} type="email" inputMode="email" autoComplete="email" />
        </Field>
        <Field label="Password" htmlFor="password" error={errors.password?.message} hint="At least 8 characters">
          <Input {...register("password")} {...fieldA11y("password", errors.password?.message)} type="password" autoComplete="new-password" />
        </Field>

        {signup.error && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {signup.error instanceof ApiError ? signup.error.userMessage : "Couldn't reach Biz-Assist. Check your connection."}
          </p>
        )}

        <Button type="submit" size="lg" className="mt-2 w-full" disabled={signup.isPending}>
          {signup.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Create account
        </Button>
        <p className="text-center text-xs text-muted">
          We process your data under POPIA and never share it with third parties for marketing. Read our{" "}
          <Link href="/privacy" className="font-medium text-primary-strong hover:underline">
            privacy policy
          </Link>
          .
        </p>
      </form>

      <p className="mt-8 text-center text-sm text-muted">
        Already have an account?{" "}
        <Link href={next ? `/login?next=${encodeURIComponent(next)}` : "/login"} className="font-semibold text-primary-strong hover:underline">
          Sign in
        </Link>
      </p>
    </>
  );
}
