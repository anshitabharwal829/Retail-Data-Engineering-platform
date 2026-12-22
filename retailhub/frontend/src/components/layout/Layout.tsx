import { Outlet } from "react-router";

import { RouteErrorBoundary } from "@/components/layout/ErrorBoundary";
import { Toaster } from "@/components/ui/toaster";
import { usePageTracking } from "@/lib/tracking";

import { Footer } from "./Footer";
import { Header } from "./Header";

export function Layout() {
  usePageTracking();
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only z-50 rounded-lg bg-white p-2 focus:not-sr-only focus:absolute focus:left-2 focus:top-2">
        Skip to content
      </a>
      <Header />
      <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6">
        <RouteErrorBoundary>
          <Outlet />
        </RouteErrorBoundary>
      </main>
      <Footer />
      <Toaster />
    </div>
  );
}
