"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Field, fieldA11y } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";
import { loginSchema, type LoginValues } from "@/lib/schemas";

/** Only follow same-site relative paths after login (no open redirects). */
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
}

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { register, handleSubmit, formState } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
  });
  const { errors } = formState;

  const login = useMutation({
    mutationFn: api.auth.login,
    onSuccess: () => router.replace(safeNext(params.get("next"))),
  });

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Welcome back</h1>
      <p className="mt-1.5 text-sm text-muted">Sign in to your business.</p>

      <form onSubmit={handleSubmit((v) => login.mutate(v))} className="mt-8 flex flex-col gap-4" noValidate>
        <Field label="Email" htmlFor="email" error={errors.email?.message}>
          <Input {...register("email")} {...fieldA11y("email", errors.email?.message)} type="email" inputMode="email" autoComplete="email" autoFocus />
        </Field>
        <Field label="Password" htmlFor="password" error={errors.password?.message}>
          <Input {...register("password")} {...fieldA11y("password", errors.password?.message)} type="password" autoComplete="current-password" />
        </Field>
        <Link href="/forgot-password" className="-mt-2 self-end rounded-md text-sm font-medium text-primary-strong hover:underline">
          Forgot password?
        </Link>

        {login.error && (
          <p role="alert" className="rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
            {login.error instanceof ApiError ? login.error.userMessage : "Couldn't reach Biz-Assist. Check your connection."}
          </p>
        )}

        <Button type="submit" size="lg" className="mt-2 w-full" disabled={login.isPending}>
          {login.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Sign in
        </Button>
      </form>

      <p className="mt-8 text-center text-sm text-muted">
        New to Biz-Assist?{" "}
        <Link href={params.get("next") ? `/register?next=${encodeURIComponent(params.get("next") ?? "")}` : "/register"} className="font-semibold text-primary-strong hover:underline">
          Create a free account
        </Link>
      </p>
    </>
  );
}
