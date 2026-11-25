"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Users } from "lucide-react";
import Link from "next/link";
import { api, queryKeys } from "@/lib/api";

export function TeamSummaryCard() {
  const team = useQuery({ queryKey: queryKeys.team, queryFn: api.team.get });
  const t = team.data;
  const line = !t
    ? "Invite your team and your accountant"
    : `${t.members.length} ${t.members.length === 1 ? "person" : "people"}${t.invites.length ? `, ${t.invites.length} invited` : ""}`;
  return (
    <Link href="/settings/team" className="card flex items-center gap-4 p-5 transition-colors hover:bg-surface-muted">
      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary-strong">
        <Users className="size-5" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-base font-semibold text-foreground">Team</span>
        <span className="block text-sm text-muted">{line}</span>
      </span>
      <ChevronRight className="size-5 text-muted" aria-hidden />
    </Link>
  );
}
