import {
  BarChart3,
  Check,
  CheckCheck,
  FileText,
  HandCoins,
  MessageCircle,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { PLANS, TRIAL_DAYS } from "@/lib/plans";
import { cn } from "@/lib/utils";

export const metadata: Metadata = {
  title: { absolute: "Biz-Assist: quote, invoice and get paid on WhatsApp" },
  description:
    "Quotes, SARS-ready tax invoices, debtor reminders, AI-written letters and monthly reports for South African small businesses. Send it all on WhatsApp.",
};

const rand = new Intl.NumberFormat("en-ZA", { style: "currency", currency: "ZAR", maximumFractionDigits: 0 });

const FEATURES: { icon: LucideIcon; title: string; body: string }[] = [
  {
    icon: FileText,
    title: "Quotes and tax invoices",
    body: "Build a quote from your products, turn it into an invoice in one tap, and send a branded PDF. VAT at 15% and everything SARS asks a tax invoice to show.",
  },
  {
    icon: MessageCircle,
    title: "Send on WhatsApp",
    body: "Your customers already live on WhatsApp. Send quotes, invoices and statements there with a Pay now link, and see when they've been read.",
  },
  {
    icon: HandCoins,
    title: "Get paid sooner",
    body: "See who owes you at a glance (current, 30, 60, 90, 120+ days), send statements, and let friendly reminders go out on their own.",
  },
  {
    icon: Sparkles,
    title: "AI that writes for you",
    body: "Proposals, quotation responses, follow-ups and price-increase letters in your business's voice. You always review before anything is sent.",
  },
  {
    icon: BarChart3,
    title: "Know your numbers",
    body: "A monthly report on the 1st: revenue, cash collected, what's outstanding, your best customers, and three plain-language suggestions.",
  },
];

const STEPS = [
  { title: "Set up in minutes", body: "Add your logo, bank details and VAT number once. It's on every document from then on." },
  { title: "Quote and invoice from your phone", body: "Works one-handed on any Android phone, and installs like an app." },
  { title: "Send, remind, get paid", body: "Customers pay by card or instant EFT straight into your own Yoco or PayFast account." },
];

const FAQ = [
  {
    q: "Do I need a credit card to start?",
    a: `No. Every new business gets ${TRIAL_DAYS} days of Pro free, then moves to the Free plan automatically. You only pay if you choose Starter or Pro.`,
  },
  {
    q: "Are the invoices valid tax invoices?",
    a: "Yes. If you're VAT registered, Biz-Assist adds the words “Tax Invoice”, your VAT number, and the customer details SARS requires, including their address on invoices over R5 000.",
  },
  {
    q: "Where does my customers' money go?",
    a: "Straight to you. You connect your own Yoco or PayFast account, so payments never pass through Biz-Assist.",
  },
  {
    q: "What about POPIA?",
    a: "Biz-Assist only sends WhatsApp messages to customers who have agreed to receive them, and lets you export everything held about a customer when they ask. Customers without tax records can be deleted completely. The privacy policy has the details.",
  },
  {
    q: "Can I cancel any time?",
    a: "Yes. Cancel from Settings and you keep your plan until the end of the month you've paid for. Your invoices and history stay.",
  },
];

/** A small, illustrative product shot: an invoice going out on WhatsApp. */
function HeroIllustration() {
  return (
    <div aria-hidden className="relative mx-auto w-full max-w-md">
      <div className="card rotate-[-2deg] p-5">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Tax invoice</p>
            <p className="mt-1 font-semibold">INV-000124</p>
          </div>
          <span className="rounded-full bg-success-soft px-2.5 py-1 text-xs font-semibold text-success-text">Paid</span>
        </div>
        <div className="mt-4 flex flex-col gap-2 text-sm">
          {[
            ["Geyser install, 150 L", "R 4 500,00"],
            ["Copper pipe 15 mm × 2,5 m", "R 213,75"],
            ["VAT 15%", "R 707,06"],
          ].map(([d, v]) => (
            <div key={d} className="flex justify-between gap-4 text-foreground-secondary">
              <span>{d}</span>
              <span className="money">{v}</span>
            </div>
          ))}
          <div className="mt-1 flex justify-between border-t border-border pt-2 font-semibold">
            <span>Total</span>
            <span className="money">R 5 420,81</span>
          </div>
        </div>
      </div>
      <div className="relative mt-4 ml-auto w-64 rotate-[2deg] rounded-2xl rounded-bl-sm bg-[#DCF8C6] p-3 text-sm text-[#0F172A] shadow-overlay sm:absolute sm:-bottom-10 sm:-left-10 sm:mt-0 sm:ml-0">
        Hi Sipho, here&apos;s invoice INV-000124 for R 5 420,81. Tap to pay online.
        <span className="mt-2 block rounded-lg bg-white/70 py-1.5 text-center font-semibold text-[#1d4ed8]">Pay now</span>
        <span className="mt-1 flex items-center justify-end gap-1 text-[11px] text-[#475569]">
          09:41 <CheckCheck className="size-3.5 text-[#3B82F6]" />
        </span>
      </div>
    </div>
  );
}

export default function LandingPage() {
  return (
    <>
      {/* Hero */}
      <section className="overflow-hidden bg-background">
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 pt-14 pb-14 sm:gap-16 sm:pb-24 md:grid-cols-[1.1fr_1fr] md:pt-20">
          <div>
            <p className="inline-flex rounded-full bg-primary-soft px-3 py-1 text-xs font-semibold text-primary-strong">
              Made for South African small businesses
            </p>
            <h1 className="mt-5 text-4xl leading-[1.1] font-semibold tracking-tight text-balance sm:text-5xl">
              Quote, invoice and get paid, right from WhatsApp.
            </h1>
            <p className="mt-5 max-w-xl text-lg text-foreground-secondary">
              Biz-Assist is the back office in your pocket: tax invoices, debtor reminders, AI-written letters and a
              monthly report, all from your phone.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/register" className={buttonVariants({ size: "lg" })}>
                Start free
              </Link>
              <Link href="#pricing" className={buttonVariants({ size: "lg", variant: "outline" })}>
                See pricing
              </Link>
            </div>
            <p className="mt-4 text-sm text-muted">
              {TRIAL_DAYS} days of Pro free · No card needed · Cancel any time
            </p>
          </div>
          <HeroIllustration />
        </div>
      </section>

      {/* Features */}
      <section id="features" aria-labelledby="features-heading" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-20">
        <h2 id="features-heading" className="max-w-2xl text-3xl font-semibold tracking-tight">
          Everything between the job and the money in the bank
        </h2>
        <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, body }) => (
            <div key={title} className="card p-6">
              <span className="grid size-10 place-items-center rounded-xl bg-primary-soft text-primary-strong">
                <Icon className="size-5" aria-hidden />
              </span>
              <h3 className="mt-4 text-base font-semibold">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-foreground-secondary">{body}</p>
            </div>
          ))}
        </div>
      </section>

      {/* How it works */}
      <section aria-labelledby="how-heading" className="bg-background">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <h2 id="how-heading" className="text-3xl font-semibold tracking-tight">
            How it works
          </h2>
          <ol className="mt-10 grid gap-5 md:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} className="card p-6">
                <span className="grid size-8 place-items-center rounded-full bg-primary-strong text-sm font-semibold text-white">
                  {i + 1}
                </span>
                <h3 className="mt-4 text-base font-semibold">{s.title}</h3>
                <p className="mt-2 text-sm text-foreground-secondary">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Pricing */}
      <section id="pricing" aria-labelledby="pricing-heading" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-20">
        <div className="max-w-2xl">
          <h2 id="pricing-heading" className="text-3xl font-semibold tracking-tight">
            Simple pricing in rand
          </h2>
          <p className="mt-3 text-foreground-secondary">
            Start on a {TRIAL_DAYS}-day Pro trial. Stay on Free as long as you like, or upgrade when you&apos;re busy.
          </p>
        </div>
        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {PLANS.map((p) => (
            <div
              key={p.id}
              className={cn(
                "flex flex-col rounded-2xl border bg-surface p-6 shadow-card",
                p.featured ? "border-primary ring-1 ring-primary" : "border-border",
              )}
            >
              <div className="flex items-center justify-between">
                <h3 className="text-lg font-semibold">{p.name}</h3>
                {p.featured && (
                  <span className="rounded-full bg-primary-soft px-2 py-0.5 text-[11px] font-semibold text-primary-strong">
                    Most popular
                  </span>
                )}
              </div>
              <p className="mt-1 text-sm text-muted">{p.tagline}</p>
              <p className="mt-5">
                <span className="money text-4xl font-semibold tracking-tight">{rand.format(p.price)}</span>
                <span className="text-sm text-muted"> /month</span>
              </p>
              <ul className="mt-5 flex flex-1 flex-col gap-2.5 text-sm">
                {p.highlights.map((h) => (
                  <li key={h} className="flex gap-2">
                    <Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
                    {h}
                  </li>
                ))}
              </ul>
              <Link
                href="/register"
                className={cn(buttonVariants({ variant: p.featured ? "primary" : "outline" }), "mt-6 w-full")}
              >
                {p.price === 0 ? "Start free" : `Try ${p.name} free`}
              </Link>
            </div>
          ))}
        </div>
        <p className="mt-4 text-sm text-muted">
          Prices include VAT. Paid plans are billed monthly through PayFast. Drafts, customers and products are always
          unlimited.
        </p>
      </section>

      {/* FAQ */}
      <section id="faq" aria-labelledby="faq-heading" className="scroll-mt-20 bg-background">
        <div className="mx-auto max-w-3xl px-5 py-20">
          <h2 id="faq-heading" className="text-3xl font-semibold tracking-tight">
            Questions
          </h2>
          <div className="mt-8 flex flex-col gap-3">
            {FAQ.map(({ q, a }) => (
              <details key={q} className="card group p-5 [&_summary::-webkit-details-marker]:hidden">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-lg font-semibold">
                  {q}
                  <span aria-hidden className="text-xl leading-none text-muted transition-transform group-open:rotate-45">
                    +
                  </span>
                </summary>
                <p className="mt-3 text-sm leading-relaxed text-foreground-secondary">
                  {a}
                  {q === "What about POPIA?" && (
                    <>
                      {" "}
                      <Link href="/privacy" className="font-semibold text-primary-strong hover:underline">
                        Privacy policy
                      </Link>
                    </>
                  )}
                </p>
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* Closing call to action */}
      <section className="mx-auto max-w-6xl px-5 py-20">
        <div className="rounded-3xl bg-primary-strong px-6 py-12 text-center text-white sm:px-12">
          <h2 className="text-3xl font-semibold tracking-tight">Send your first invoice today</h2>
          <p className="mx-auto mt-3 max-w-xl text-white/85">
            Set up takes about five minutes. Your first {TRIAL_DAYS} days are on us.
          </p>
          <Link
            href="/register"
            className={cn(buttonVariants({ size: "lg" }), "mt-8 bg-white text-primary-strong hover:bg-white/90")}
          >
            Create your free account
          </Link>
        </div>
      </section>
    </>
  );
}
