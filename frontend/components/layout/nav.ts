import type { Role } from "@/lib/schemas";
import {
  BarChart3,
  Banknote,
  Calculator,
  Landmark,
  FileText,
  HandCoins,
  LayoutDashboard,
  MessageCircle,
  Package,
  Receipt,
  Settings,
  Sparkles,
  Truck,
  Users,
  type LucideIcon,
} from "lucide-react";

/** `roles`: who sees it (everyone when left out). */
export type NavItem = { href: string; label: string; icon: LucideIcon; roles?: Role[] };

const DOERS: Role[] = ["owner", "admin", "staff"];
const BOOKS: Role[] = ["owner", "admin", "accountant"];

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  { label: "Overview", items: [{ href: "/dashboard", label: "Dashboard", icon: LayoutDashboard }] },
  {
    label: "Sales",
    items: [
      { href: "/quotes", label: "Quotes", icon: FileText },
      { href: "/invoices", label: "Invoices", icon: Receipt },
      { href: "/deliveries", label: "Deliveries", icon: Truck },
      { href: "/debtors", label: "Debtors", icon: HandCoins },
      { href: "/bank", label: "Bank", icon: Landmark, roles: DOERS },
      { href: "/customers", label: "Customers", icon: Users },
      { href: "/products", label: "Products", icon: Package },
    ],
  },
  {
    label: "Grow",
    items: [
      { href: "/ai-writer", label: "AI Writer", icon: Sparkles, roles: DOERS },
      { href: "/reports", label: "Reports", icon: BarChart3 },
      { href: "/accounting", label: "Accounting", icon: Calculator, roles: BOOKS },
      // Accountants never see customers' WhatsApp conversations (POPIA: least access).
      { href: "/whatsapp", label: "WhatsApp", icon: MessageCircle, roles: DOERS },
    ],
  },
];

export const SETTINGS_ITEM: NavItem = { href: "/settings", label: "Settings", icon: Settings };

/** Bottom bar on phones: the four things owners do most, plus "New" in the middle. */
export const MOBILE_TABS: NavItem[] = [
  { href: "/dashboard", label: "Home", icon: LayoutDashboard },
  { href: "/invoices", label: "Invoices", icon: Receipt },
  { href: "/customers", label: "Customers", icon: Users },
  { href: "/whatsapp", label: "WhatsApp", icon: MessageCircle },
];

export const CREATE_ACTIONS: NavItem[] = [
  { href: "/invoices/new", label: "Invoice", icon: Receipt },
  { href: "/quotes/new", label: "Quote", icon: FileText },
  { href: "/customers?new=1", label: "Customer", icon: Users },
  { href: "/invoices?payment=1", label: "Record payment", icon: Banknote },
  { href: "/ai-writer?new=1", label: "AI document", icon: Sparkles },
];

const allowed = (role: Role | null | undefined) => (item: NavItem) =>
  !item.roles || (role != null && item.roles.includes(role));

export function navGroupsFor(role: Role | null | undefined) {
  return NAV_GROUPS.map((g) => ({ ...g, items: g.items.filter(allowed(role)) })).filter((g) => g.items.length);
}

/** Accountants only read: no "New" button anywhere. */
export function canCreate(role: Role | null | undefined) {
  return role !== "accountant";
}

export function mobileTabsFor(role: Role | null | undefined): NavItem[] {
  if (role === "accountant") {
    return [
      { href: "/dashboard", label: "Home", icon: LayoutDashboard },
      { href: "/invoices", label: "Invoices", icon: Receipt },
      { href: "/reports", label: "Reports", icon: BarChart3 },
      { href: "/accounting", label: "VAT", icon: Calculator },
    ];
  }
  return MOBILE_TABS;
}

export function isActive(pathname: string, href: string) {
  const base = href.split("?")[0] ?? href;
  return pathname === base || pathname.startsWith(`${base}/`);
}
