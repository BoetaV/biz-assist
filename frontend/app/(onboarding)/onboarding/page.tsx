import type { Metadata } from "next";
import { BusinessProfileForm } from "@/components/business/BusinessProfileForm";
import { Logo } from "@/components/layout/Logo";

export const metadata: Metadata = { title: "Set up your business" };

export default function OnboardingPage() {
  return (
    <div className="min-h-dvh bg-background">
      <header className="mx-auto flex h-16 max-w-2xl items-center px-5">
        <Logo />
      </header>
      <main id="main" className="mx-auto max-w-2xl px-4 pb-16">
        <div className="card p-5 sm:p-8">
          <BusinessProfileForm mode="create" />
        </div>
        <p className="mt-4 text-center text-xs text-foreground-secondary">
          You can change all of this later in Settings.
        </p>
      </main>
    </div>
  );
}
