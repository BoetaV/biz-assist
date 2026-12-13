import type { Metadata } from "next";

// Delivery links are private: keep them out of search engines.
export const metadata: Metadata = { title: "Sign for a delivery", robots: { index: false, follow: false } };

export default function DeliveryLinkLayout({ children }: { children: React.ReactNode }) {
  return children;
}
