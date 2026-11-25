"use client";

import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, api, getActiveBusinessId, queryKeys, setActiveBusinessId } from "@/lib/api";
import type { Business, Me } from "@/lib/schemas";
import { cn } from "@/lib/utils";
import { CommandMenu } from "./CommandMenu";
import { MobileNav } from "./MobileNav";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";

const SIDEBAR_KEY = "ba_sidebar_collapsed";

type Session = { me: Me; business: Business };
const SessionContext = createContext<Session | null>(null);

/** The signed-in user and active business. Only usable inside the (app) layout. */
export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside AppShell");
  return ctx;
}

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);

  useEffect(() => setCollapsed(localStorage.getItem(SIDEBAR_KEY) === "1"), []);
  const toggle = () =>
    setCollapsed((c) => {
      localStorage.setItem(SIDEBAR_KEY, c ? "0" : "1");
      return !c;
    });

  const me = useQuery({ queryKey: queryKeys.me, queryFn: api.auth.me });
  const businessId = typeof window === "undefined" ? null : getActiveBusinessId();
  const business = useQuery({
    queryKey: queryKeys.business(businessId),
    queryFn: api.business.current,
    enabled: me.isSuccess,
  });

  useEffect(() => {
    const err = me.error ?? business.error;
    if (!(err instanceof ApiError)) return;
    if (err.status === 401) router.replace("/login");
    else if (err.status === 409) router.replace("/onboarding");
    else if (err.status === 403) {
      // Stored business no longer accessible (removed from team): fall back to the default.
      setActiveBusinessId(null);
      window.location.reload();
    }
  }, [me.error, business.error, router]);

  if (!me.data || !business.data) {
    return (
      <div className="grid min-h-dvh place-items-center" role="status">
        <Loader2 className="size-6 animate-spin text-primary" aria-hidden />
        <span className="sr-only">Loading your business…</span>
      </div>
    );
  }

  return (
    <SessionContext.Provider value={{ me: me.data, business: business.data }}>
      <div className="flex min-h-dvh">
        <Sidebar collapsed={collapsed} onToggle={toggle} />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar me={me.data} business={business.data} onOpenSearch={() => setSearchOpen(true)} />
          <main
            id="main"
            className={cn("mx-auto w-full max-w-[1400px] flex-1 px-4 pt-5 pb-28 sm:pt-6 md:pb-10 lg:px-8")}
          >
            {business.data.role === "accountant" && (
              <p
                role="note"
                className="mb-4 rounded-xl bg-primary-soft px-4 py-2.5 text-sm text-primary-strong"
              >
                You&apos;re viewing {business.data.trading_name ?? business.data.name} as its accountant: you can
                see everything and download exports, but not make changes.
              </p>
            )}
            {children}
          </main>
        </div>
      </div>
      <MobileNav />
      <CommandMenu open={searchOpen} onOpenChange={setSearchOpen} />
    </SessionContext.Provider>
  );
}
