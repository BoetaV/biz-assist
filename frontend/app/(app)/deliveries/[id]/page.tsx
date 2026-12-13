import type { Metadata } from "next";
import { DeliveryDetail } from "@/components/deliveries/DeliveryDetail";

export const metadata: Metadata = { title: "Delivery note" };

export default function DeliveryPage() {
  return <DeliveryDetail />;
}
