"use client";

import { CheckCircle2, TriangleAlert, X } from "lucide-react";
import Link from "next/link";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

type ToastAction = { label: string; href: string };
type Toast = { id: number; message: string; tone: "success" | "error"; action?: ToastAction };
type ToastFn = (message: string, tone?: Toast["tone"], action?: ToastAction) => void;

const ToastContext = createContext<ToastFn>(() => undefined);

export function useToast(): ToastFn {
  return useContext(ToastContext);
}

let nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const toast = useCallback<ToastFn>(
    (message, tone = "success", action) => {
      const id = nextId++;
      // The same message twice (e.g. a screen's own error handler and the global plan-limit
      // one) shows once, keeping whichever brought an action.
      setToasts((t) => {
        const same = t.find((x) => x.message === message);
        return [...t.filter((x) => x !== same).slice(-2), { id, message, tone, action: action ?? same?.action }];
      });
      setTimeout(() => dismiss(id), action ? 10000 : tone === "error" ? 6000 : 3500);
    },
    [dismiss],
  );

  return (
    <ToastContext.Provider value={toast}>
      {children}
      {/* Above the phone bottom bar, bottom-right on desktop. */}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-3 bottom-24 z-[60] flex flex-col items-center gap-2 md:inset-x-auto md:right-6 md:bottom-6 md:items-end"
      >
        {toasts.map((t) => {
          const Icon = t.tone === "success" ? CheckCircle2 : TriangleAlert;
          return (
            <div
              key={t.id}
              role={t.tone === "error" ? "alert" : "status"}
              className="pointer-events-auto flex w-full max-w-sm animate-[slide-up_200ms_ease-out] items-center gap-3 rounded-2xl border border-border bg-surface px-4 py-3 text-sm shadow-overlay"
            >
              <Icon
                className={cn("size-5 shrink-0", t.tone === "success" ? "text-success" : "text-danger")}
                aria-hidden
              />
              <p className="flex-1 text-foreground">
                {t.message}
                {t.action && (
                  <>
                    {" "}
                    <Link
                      href={t.action.href}
                      onClick={() => dismiss(t.id)}
                      className="font-semibold whitespace-nowrap text-primary-strong hover:underline"
                    >
                      {t.action.label}
                    </Link>
                  </>
                )}
              </p>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                className="grid size-8 place-items-center rounded-lg text-muted hover:bg-surface-muted"
                aria-label="Dismiss"
              >
                <X className="size-4" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
