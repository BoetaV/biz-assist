"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Loader2, Users } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Logo } from "@/components/layout/Logo";
import { ROLE_INFO } from "@/components/team/TeamView";
import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError, api, setActiveBusinessId } from "@/lib/api";
import { cn } from "@/lib/utils";

const GONE = {
  expired: "This invitation has expired. Ask whoever invited you for a new link.",
  used: "This invitation has already been used.",
  revoked: "This invitation was cancelled.",
} as const;

export default function InvitePage() {
  const { token } = useParams<{ token: string }>();
  const info = useQuery({ queryKey: ["invite", token], queryFn: () => api.invites.info(token), retry: false });
  // Signed in? (401 = no; that's fine here.)
  const me = useQuery({ queryKey: ["me"], queryFn: api.auth.me, retry: false });
  const accept = useMutation({
    mutationFn: () => api.invites.accept(token),
    onSuccess: ({ business_id }) => {
      setActiveBusinessId(business_id);
      window.location.assign("/dashboard"); // full load: fresh session, business list and nav
    },
  });

  const here = `/invite/${token}`;
  const i = info.data;
  const signedInAs = me.data?.user.email;
  const wrongAccount = i && signedInAs && signedInAs.toLowerCase() !== i.email;

  return (
    <main id="main" className="grid min-h-dvh place-items-center bg-background px-5 py-10">
      <div className="w-full max-w-md">
        <Logo className="mb-6 justify-center" />
        <div className="card p-6 sm:p-8">
          {info.isPending || me.isPending ? (
            <div className="flex justify-center py-10" aria-busy aria-label="Loading invitation">
              <Loader2 className="size-6 animate-spin text-muted" />
            </div>
          ) : !i ? (
            <>
              <h1 className="text-xl font-semibold">Invitation not found</h1>
              <p className="mt-2 text-sm text-foreground-secondary">
                {info.error instanceof ApiError ? info.error.userMessage : "This link isn't valid."} Check you copied the
                whole link.
              </p>
            </>
          ) : i.state !== "valid" ? (
            <>
              <h1 className="text-xl font-semibold">Join {i.business_name}</h1>
              <p className="mt-2 text-sm text-foreground-secondary">{GONE[i.state]}</p>
            </>
          ) : (
            <>
              <span className="grid size-12 place-items-center rounded-2xl bg-primary-soft text-primary-strong">
                <Users className="size-6" aria-hidden />
              </span>
              <h1 className="mt-4 text-xl font-semibold tracking-tight">Join {i.business_name} on Biz-Assist</h1>
              <p className="mt-2 text-sm text-foreground-secondary">
                {i.invited_by ?? "The owner"} invited <strong className="text-foreground">{i.email}</strong> to join as{" "}
                <strong className="text-foreground">{ROLE_INFO[i.role].label}</strong>.
              </p>
              <p className="mt-2 rounded-xl bg-surface-muted px-3 py-2 text-sm text-foreground-secondary">
                {ROLE_INFO[i.role].label}: {ROLE_INFO[i.role].help}.
              </p>

              {accept.error && (
                <p role="alert" className="mt-4 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger-text">
                  {accept.error instanceof ApiError ? accept.error.userMessage : "Couldn't join. Try again."}
                </p>
              )}

              {!signedInAs ? (
                <div className="mt-6 flex flex-col gap-2">
                  <Link
                    href={`/register?next=${encodeURIComponent(here)}&email=${encodeURIComponent(i.email)}`}
                    className={cn(buttonVariants({ size: "lg" }), "w-full")}
                  >
                    Create my account
                  </Link>
                  <Link
                    href={`/login?next=${encodeURIComponent(here)}`}
                    className={cn(buttonVariants({ size: "lg", variant: "outline" }), "w-full")}
                  >
                    I already have an account
                  </Link>
                </div>
              ) : wrongAccount ? (
                <div className="mt-6 flex flex-col gap-3">
                  <p className="rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning-text">
                    You&apos;re signed in as {signedInAs}. Sign out, then sign in or sign up with {i.email} to accept.
                  </p>
                  <Button
                    variant="outline"
                    onClick={() => void api.auth.logout().finally(() => window.location.reload())}
                  >
                    Sign out
                  </Button>
                </div>
              ) : (
                <Button size="lg" className="mt-6 w-full" onClick={() => accept.mutate()} disabled={accept.isPending}>
                  {accept.isPending && <Loader2 className="animate-spin" aria-hidden />}
                  Join {i.business_name}
                </Button>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  );
}
