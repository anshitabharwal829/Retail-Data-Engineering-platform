import type { ReactElement } from "react";
import { SiteFooter } from "@/components/SiteFooter";
import { SiteHeader } from "@/components/SiteHeader";
import { usePath } from "@/lib/router";
import DashboardPage from "@/pages/DashboardPage";
import HomePage from "@/pages/HomePage";
import HowItWorksPage from "@/pages/HowItWorksPage";

const PAGES: Record<string, { title: string; el: ReactElement }> = {
  "/": { title: "RetailHub | Retail store & analytics", el: <HomePage /> },
  "/dashboard": { title: "Analytics | RetailHub", el: <DashboardPage /> },
  "/how-it-works": { title: "How it works | RetailHub", el: <HowItWorksPage /> },
};

export default function App() {
  const path = usePath();
  const page = PAGES[path] ?? PAGES["/"];
  document.title = page.title;
  return (
    <>
      <SiteHeader />
      <main className="page">{page.el}</main>
      <SiteFooter />
    </>
  );
}
