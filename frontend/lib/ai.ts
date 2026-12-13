import {
  BellRing,
  FileSignature,
  FileText,
  ListChecks,
  Mail,
  MessageSquareReply,
  TrendingUp,
  type LucideIcon,
} from "lucide-react";
import type { AiKind } from "@/lib/schemas";

export const AI_KINDS: Record<
  AiKind,
  { label: string; blurb: string; icon: LucideIcon; placeholder: string; link?: "quote" | "invoice" }
> = {
  proposal: {
    label: "Proposal",
    blurb: "Win the job: scope, approach, timeline and price.",
    icon: FileSignature,
    placeholder: "e.g. Replace 2 geysers with 150L solar-ready units, include plumbing and COC. Start within 2 weeks. Customer worried about load-shedding.",
    link: "quote",
  },
  cover_letter: {
    label: "Cover letter",
    blurb: "To send with a quote or proposal.",
    icon: Mail,
    placeholder: "e.g. Enclosing our quote for the office renovation. 12 years' experience, local team, 6-month workmanship guarantee.",
    link: "quote",
  },
  payment_reminder: {
    label: "Payment reminder",
    blurb: "Polite, firm or final, for WhatsApp or email.",
    icon: BellRing,
    placeholder: "Optional: anything to mention, e.g. 'they promised to pay on Friday'.",
    link: "invoice",
  },
  follow_up: {
    label: "Quote follow-up",
    blurb: "Check in on a quote that hasn't been answered.",
    icon: MessageSquareReply,
    placeholder: "e.g. Sent the quote last week; offer to adjust the scope if the budget is tight.",
    link: "quote",
  },
  quotation_response: {
    label: "Quotation response (RFQ)",
    blurb: "Answer a customer's request for quotation, point by point.",
    icon: ListChecks,
    placeholder: "Paste what the customer asked for, then add your strengths: experience, team size, guarantees…",
  },
  price_increase: {
    label: "Price increase notice",
    blurb: "Explain a price change clearly and keep the customer.",
    icon: TrendingUp,
    placeholder: "e.g. Rates up 8% from 1 March because of supplier and fuel increases. Existing quotes honoured until 28 Feb.",
  },
  letter: {
    label: "Letter",
    blurb: "Any other business letter.",
    icon: FileText,
    placeholder: "Who it's to, what it's about, and the points to make.",
  },
};

export const TONES = [
  { value: "friendly", label: "Friendly" },
  { value: "professional", label: "Professional" },
  { value: "formal", label: "Formal" },
  { value: "firm", label: "Firm" },
] as const;

export const LANGUAGES = [
  { value: "en", label: "English" },
  { value: "af", label: "Afrikaans" },
  { value: "zu", label: "isiZulu" },
  { value: "xh", label: "isiXhosa" },
] as const;

export const LENGTHS = [
  { value: "short", label: "Short" },
  { value: "standard", label: "Standard" },
  { value: "detailed", label: "Detailed" },
] as const;
