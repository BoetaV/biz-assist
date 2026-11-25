"use client";

import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { ToastProvider, useToast } from "@/components/ui/toast";
import { ApiError, queryKeys } from "@/lib/api";

/** Any action refused by the plan (HTTP 402) gets an "Upgrade" link, wherever it happened. */
function PlanLimitPrompt() {
  const qc = useQueryClient();
  const toast = useToast();
  useEffect(
    () =>
      qc.getMutationCache().subscribe((event) => {
        if (event.type !== "updated" || event.action.type !== "error") return;
        const err = event.action.error;
        if (err instanceof ApiError && err.isPlanLimit) {
          toast(err.userMessage, "error", { label: "See plans", href: "/settings/billing" });
          void qc.invalidateQueries({ queryKey: queryKeys.billing });
        }
      }),
    [qc, toast],
  );
  return null;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            // Don't retry auth/tenant/validation errors; do retry flaky mobile connections.
            retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>
        <PlanLimitPrompt />
        {children}
      </ToastProvider>
    </QueryClientProvider>
  );
}
