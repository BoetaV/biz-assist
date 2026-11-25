import type { Metadata } from "next";

// Customer document links are private: keep them out of search engines.
export const metadata: Metadata = { title: "Document", robots: { index: false, follow: false } };

export default function PublicDocumentLayout({ children }: { children: React.ReactNode }) {
  return children;
}
