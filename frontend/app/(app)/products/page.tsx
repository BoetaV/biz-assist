import type { Metadata } from "next";
import { Suspense } from "react";
import { ProductsView } from "./ProductsView";

export const metadata: Metadata = { title: "Products & services" };

export default function ProductsPage() {
  return (
    <Suspense>
      <ProductsView />
    </Suspense>
  );
}
