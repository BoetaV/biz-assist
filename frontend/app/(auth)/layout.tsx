import { CheckCircle2 } from "lucide-react";
import { Logo } from "@/components/layout/Logo";

const POINTS = [
  "Quotes and tax invoices in under a minute",
  "Send on WhatsApp with a Pay now link",
  "Know who owes you, and remind them automatically",
];

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_minmax(0,520px)]">
      <aside className="relative hidden overflow-hidden bg-primary-strong p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <span className="flex items-center gap-2.5 text-[17px] font-semibold">
          <span className="grid size-9 place-items-center rounded-xl bg-white text-[15px] font-bold text-primary-strong">B</span>
          Biz-Assist
        </span>
        <div className="max-w-md">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">
            The back office for your business, in your pocket.
          </h2>
          <ul className="mt-8 flex flex-col gap-3 text-[15px] text-white/90">
            {POINTS.map((p) => (
              <li key={p} className="flex items-center gap-3">
                <CheckCircle2 className="size-5 shrink-0" aria-hidden />
                {p}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm text-white/70">Made for South African small businesses.</p>
        <div aria-hidden className="pointer-events-none absolute -right-24 -bottom-24 size-96 rounded-full bg-white/10" />
        <div aria-hidden className="pointer-events-none absolute top-24 -right-10 size-40 rounded-full bg-white/5" />
      </aside>
      <main id="main" className="flex flex-col bg-surface px-5 py-8 sm:px-10">
        <Logo className="lg:hidden" />
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">{children}</div>
      </main>
    </div>
  );
}
