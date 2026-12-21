import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "E-Commerce Orders Dashboard",
  description: "Sales, orders and customer analytics for the retail data platform.",
};

export const viewport: Viewport = { themeColor: "#0d0b14", colorScheme: "dark" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
