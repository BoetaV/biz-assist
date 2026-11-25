"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Link2, Loader2, MessageCircle, UserPlus, X } from "lucide-react";
import { useState } from "react";
import { useSession } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, queryKeys } from "@/lib/api";
import { formatDate, whatsappMessageLink } from "@/lib/format";
import type { InvitableRole, NewInvite, Role, Team } from "@/lib/schemas";

export const ROLE_INFO: Record<Role, { label: string; help: string }> = {
  owner: { label: "Owner", help: "Everything, including billing and the team" },
  admin: { label: "Admin", help: "Everything except billing; can invite staff and accountants" },
  staff: { label: "Staff", help: "Quotes, invoices, customers, payments and WhatsApp" },
  accountant: { label: "Accountant", help: "Read-only, plus VAT summary and exports. Free seat" },
};

const SELECT =
  "h-11 rounded-xl border border-border bg-surface px-3 text-[15px] sm:h-10 sm:text-sm disabled:opacity-60";

function invitableBy(role: Role): InvitableRole[] {
  if (role === "owner") return ["staff", "admin", "accountant"];
  if (role === "admin") return ["staff"];
  return [];
}

/** Shown once after inviting: the link to pass on (it isn't stored, so it can't be shown again). */
function ShareLink({ invite, businessName, onClose }: { invite: NewInvite; businessName: string; onClose: () => void }) {
  const toast = useToast();
  const message = `You're invited to join ${businessName} on Biz-Assist. Sign up or sign in with ${invite.email} here: ${invite.url}`;
  return (
    <div role="status" className="rounded-2xl border border-primary/40 bg-primary-soft p-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-semibold text-primary-strong">Send this link to {invite.email}</p>
        <button type="button" onClick={onClose} aria-label="Close" className="grid size-8 place-items-center rounded-lg text-muted hover:bg-surface">
          <X className="size-4" />
        </button>
      </div>
      <p className="mt-1 text-xs text-foreground-secondary">
        It works once, only for that email address, and expires on {formatDate(invite.expires_at)}.
      </p>
      <p className="mt-3 rounded-xl bg-surface px-3 py-2 font-mono text-xs break-all">{invite.url}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button asChild size="sm">
          <a href={whatsappMessageLink(null, message)} target="_blank" rel="noopener noreferrer">
            <MessageCircle aria-hidden /> Send on WhatsApp
          </a>
        </Button>
        <Button asChild size="sm" variant="outline">
          <a href={`mailto:${invite.email}?subject=${encodeURIComponent(`Join ${businessName} on Biz-Assist`)}&body=${encodeURIComponent(message)}`}>
            Email
          </a>
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() => void navigator.clipboard.writeText(invite.url).then(() => toast("Link copied"))}
        >
          <Copy aria-hidden /> Copy link
        </Button>
      </div>
    </div>
  );
}

function InviteForm({ roles, onInvited }: { roles: InvitableRole[]; onInvited: (i: NewInvite) => void }) {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<InvitableRole>(roles[0] ?? "staff");
  const invite = useMutation({
    mutationFn: () => api.team.invite(email.trim(), role),
    onSuccess: (inv) => {
      setEmail("");
      void qc.invalidateQueries({ queryKey: queryKeys.team });
      onInvited(inv);
    },
  });
  return (
    <div className="flex flex-col gap-2">
    <form
      onSubmit={(e) => {
        e.preventDefault();
        invite.mutate();
      }}
      className="flex flex-col gap-3 sm:flex-row sm:items-end"
    >
      <Field label="Email address" htmlFor="invite-email" className="flex-1">
        <Input id="invite-email" type="email" inputMode="email" autoComplete="off" required value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      <Field label="Role" htmlFor="invite-role">
        <select id="invite-role" value={role} onChange={(e) => setRole(e.target.value as InvitableRole)} className={SELECT}>
          {roles.map((r) => (
            <option key={r} value={r}>
              {ROLE_INFO[r].label}
            </option>
          ))}
        </select>
      </Field>
      <Button type="submit" disabled={invite.isPending || !email.trim()}>
        {invite.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <UserPlus aria-hidden />}
        Invite
      </Button>
    </form>
      {invite.error && (
        <p role="alert" className="text-sm text-danger-text">
          {invite.error instanceof ApiError ? invite.error.userMessage : "Couldn't send the invitation"}
        </p>
      )}
    </div>
  );
}

export function TeamView() {
  const { business } = useSession();
  const me = business.role as Role;
  const qc = useQueryClient();
  const toast = useToast();
  const team = useQuery({ queryKey: queryKeys.team, queryFn: api.team.get });
  const [shared, setShared] = useState<NewInvite | null>(null);
  const [removing, setRemoving] = useState<Team["members"][number] | null>(null);

  const refresh = () => void qc.invalidateQueries({ queryKey: queryKeys.team });
  const err = (e: unknown) => toast(e instanceof ApiError ? e.userMessage : "Something went wrong", "error");
  const changeRole = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: InvitableRole }) => api.team.changeRole(userId, role),
    onSuccess: () => {
      refresh();
      toast("Role changed");
    },
    onError: err,
  });
  const remove = useMutation({
    mutationFn: (userId: string) => api.team.remove(userId),
    onSuccess: () => {
      setRemoving(null);
      refresh();
      toast("Removed from the team");
    },
    onError: err,
  });
  const revoke = useMutation({ mutationFn: api.team.revoke, onSuccess: refresh, onError: err });
  const newLink = useMutation({ mutationFn: api.team.newLink, onSuccess: (i) => (setShared(i), refresh()), onError: err });

  if (team.isPending) return <div className="card h-64 animate-pulse" aria-busy aria-label="Loading your team" />;
  if (team.isError) return <p className="card p-5 text-sm text-danger-text">Couldn&apos;t load your team.</p>;
  const t = team.data;
  const roles = invitableBy(me);
  const canRemove = (target: Role) => target !== "owner" && (me === "owner" || (me === "admin" && target === "staff"));

  return (
    <div className="flex flex-col gap-5">
      {roles.length > 0 && (
        <Card>
          <CardHeader
            title="Invite someone"
            description={`${t.seats_used} of ${t.seats} ${t.seats === 1 ? "seat" : "seats"} used on your plan. Accountants are free.`}
          />
          <CardBody className="flex flex-col gap-4">
            {shared ? (
              <ShareLink invite={shared} businessName={business.trading_name ?? business.name} onClose={() => setShared(null)} />
            ) : (
              <InviteForm roles={roles} onInvited={setShared} />
            )}
          </CardBody>
        </Card>
      )}

      <Card>
        <CardHeader title="People" />
        <ul className="divide-y divide-border">
          {t.members.map((m) => (
            <li key={m.user_id} className="flex flex-wrap items-center gap-3 px-5 py-4">
              <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft font-semibold text-primary-strong">
                {(m.name ?? m.email).charAt(0).toUpperCase()}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium">
                  {m.name ?? m.email} {m.is_you && <span className="text-sm font-normal text-muted">(you)</span>}
                </span>
                <span className="block truncate text-sm text-muted">
                  {m.email} · joined {formatDate(m.joined_at)}
                </span>
              </span>
              {me === "owner" && m.role !== "owner" ? (
                <>
                  <label htmlFor={`role-${m.user_id}`} className="sr-only">
                    Role for {m.name ?? m.email}
                  </label>
                  <select
                    id={`role-${m.user_id}`}
                    value={m.role}
                    disabled={changeRole.isPending}
                    onChange={(e) => changeRole.mutate({ userId: m.user_id, role: e.target.value as InvitableRole })}
                    className={SELECT}
                  >
                    {(["admin", "staff", "accountant"] as const).map((r) => (
                      <option key={r} value={r}>
                        {ROLE_INFO[r].label}
                      </option>
                    ))}
                  </select>
                </>
              ) : (
                <span className="rounded-full bg-surface-muted px-2.5 py-1 text-xs font-semibold text-foreground-secondary">
                  {ROLE_INFO[m.role].label}
                </span>
              )}
              {!m.is_you && canRemove(m.role) && (
                <Button variant="ghost" size="sm" onClick={() => setRemoving(m)}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Card>

      {t.invites.length > 0 && (
        <Card>
          <CardHeader title="Waiting to join" description="They haven't accepted yet." />
          <ul className="divide-y divide-border">
            {t.invites.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 px-5 py-4">
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{i.email}</span>
                  <span className="block text-sm text-muted">
                    {ROLE_INFO[i.role].label} · link expires {formatDate(i.expires_at)}
                  </span>
                </span>
                {roles.includes(i.role as InvitableRole) && (
                  <>
                    <Button variant="outline" size="sm" onClick={() => newLink.mutate(i.id)} disabled={newLink.isPending}>
                      <Link2 aria-hidden /> New link
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => revoke.mutate(i.id)} disabled={revoke.isPending}>
                      Cancel
                    </Button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card>
        <CardHeader title="What each role can do" />
        <CardBody>
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            {(Object.keys(ROLE_INFO) as Role[]).map((r) => (
              <div key={r}>
                <dt className="font-semibold">{ROLE_INFO[r].label}</dt>
                <dd className="text-foreground-secondary">{ROLE_INFO[r].help}</dd>
              </div>
            ))}
          </dl>
        </CardBody>
      </Card>

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Remove ${removing?.name ?? removing?.email ?? ""}?`}
        description="They lose access straight away. Everything they created stays in the business."
        confirmLabel="Remove"
        pending={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing.user_id)}
      />
    </div>
  );
}
