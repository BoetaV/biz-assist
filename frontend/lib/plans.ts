// The price list for public pages (landing page). The app itself reads plans from the API.
// Keep in step with backend/app/services/plans.py.

export type PublicPlan = {
  id: "free" | "starter" | "pro";
  name: string;
  price: number; // ZAR per month, VAT inclusive
  tagline: string;
  highlights: string[];
  featured?: boolean;
};

export const TRIAL_DAYS = 14;

export const PLANS: PublicPlan[] = [
  {
    id: "free",
    name: "Free",
    price: 0,
    tagline: "For getting started",
    highlights: [
      "10 quotes or invoices a month",
      "Unlimited customers and products",
      "Send on WhatsApp from your phone",
      "Online Pay now links",
      "Monthly business report",
    ],
  },
  {
    id: "starter",
    name: "Starter",
    price: 149,
    tagline: "For a growing small business",
    featured: true,
    highlights: [
      "Unlimited quotes and invoices",
      "50 AI-written documents a month",
      "200 WhatsApp messages from Biz-Assist",
      "Automatic payment reminders",
      "Up to 3 team members",
    ],
  },
  {
    id: "pro",
    name: "Pro",
    price: 299,
    tagline: "For busy teams that live on WhatsApp",
    highlights: [
      "Unlimited quotes and invoices",
      "300 AI-written documents a month",
      "1 000 WhatsApp messages from Biz-Assist",
      "Automatic payment reminders",
      "Up to 10 team members, priority support",
    ],
  },
];
