"use client";

import { PlanSummaryCard } from "@/components/billing/PlanSummaryCard";
import { TeamSummaryCard } from "@/components/team/TeamSummaryCard";
import { AccountCard } from "@/components/business/AccountCard";
import { BusinessProfileForm } from "@/components/business/BusinessProfileForm";
import { PaymentsSettingsCard } from "@/components/business/PaymentsSettingsCard";
import { ReminderRulesCard } from "@/components/business/ReminderRulesCard";
import { WhatsAppSettingsCard } from "@/components/business/WhatsAppSettingsCard";
import { useSession } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";

export default function SettingsPage() {
  const { business } = useSession();
  const canEdit = business.role === "owner" || business.role === "admin";

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Settings" description="Your business profile, as it appears on every quote and invoice." />
      <div className="flex flex-col gap-5">
        <div className="grid gap-5 sm:grid-cols-2">
          <PlanSummaryCard />
          <TeamSummaryCard />
        </div>
        <AccountCard />
        <PaymentsSettingsCard canEdit={canEdit} />
        <WhatsAppSettingsCard canEdit={canEdit} />
        <ReminderRulesCard canEdit={canEdit} />
        {canEdit ? (
          <BusinessProfileForm key={business.id} mode="edit" business={business} />
        ) : (
          <p className="card p-5 text-sm text-muted">Only the owner or an admin can change business settings.</p>
        )}
      </div>
    </div>
  );
}
