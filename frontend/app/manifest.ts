import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Biz-Assist",
    short_name: "Biz-Assist",
    description: "Quotes, invoices, payments and WhatsApp for your business",
    start_url: "/dashboard",
    display: "standalone",
    orientation: "portrait",
    background_color: "#EEF2FB",
    theme_color: "#3B6EF6",
    icons: [
      { src: "/icon", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/apple-icon", sizes: "180x180", type: "image/png" },
    ],
  };
}
