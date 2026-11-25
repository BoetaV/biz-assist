import Link from "next/link";
import { Logo } from "@/components/layout/Logo";
import { buttonVariants } from "@/components/ui/button";
import { COMPANY } from "@/lib/company";

export function MarketingHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-border/70 bg-surface/90 backdrop-blur">
      <nav aria-label="Main" className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5">
        <Link href="/" className="rounded-xl" aria-label="Biz-Assist home">
          <Logo />
        </Link>
        <div className="hidden items-center gap-6 text-sm font-medium text-foreground-secondary md:flex">
          <Link href="/#features" className="hover:text-foreground">Features</Link>
          <Link href="/#pricing" className="hover:text-foreground">Pricing</Link>
          <Link href="/#faq" className="hover:text-foreground">Questions</Link>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Link href="/login" className={buttonVariants({ variant: "ghost", size: "sm" })}>
            Sign in
          </Link>
          <Link href="/register" className={buttonVariants({ size: "sm" })}>
            Start free
          </Link>
        </div>
      </nav>
    </header>
  );
}

export function MarketingFooter() {
  return (
    <footer className="border-t border-border bg-surface">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-10 text-sm text-muted sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-col gap-2">
          <Logo />
          <p>The back office for South African small businesses.</p>
        </div>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2">
          <Link href="/#pricing" className="hover:text-foreground">Pricing</Link>
          <Link href="/privacy" className="hover:text-foreground">Privacy policy (POPIA)</Link>
          <a href={`mailto:${COMPANY.supportEmail}`} className="hover:text-foreground">Contact</a>
          <Link href="/login" className="hover:text-foreground">Sign in</Link>
        </nav>
      </div>
      <p className="mx-auto max-w-6xl px-5 pb-8 text-xs text-muted">
        © {new Date().getFullYear()} {COMPANY.legalName}. Prices in South African rand, VAT inclusive.
      </p>
    </footer>
  );
}
