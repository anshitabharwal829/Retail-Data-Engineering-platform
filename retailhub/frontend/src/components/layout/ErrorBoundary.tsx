import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import { useLocation } from "react-router";

import { Button } from "@/components/ui/button";

interface Props {
  children: ReactNode;
  /** Shown above the message, e.g. "This page" or "The admin panel". */
  area?: string;
}

interface State {
  error: Error | null;
}

/**
 * Catches a crash while rendering, so one broken page does not blank the whole app:
 * the header, footer and navigation stay usable. Use RouteErrorBoundary around an
 * <Outlet />, which clears the error when the visitor goes to another page.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page crashed:", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="mx-auto max-w-lg rounded-2xl border border-border bg-white p-8 text-center shadow-card">
        <AlertTriangle className="mx-auto size-10 text-amber-500" aria-hidden />
        <h1 className="mt-3 text-xl font-bold text-ink">{this.props.area ?? "This page"} hit a problem</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Something went wrong while showing it. The rest of the site still works. Try again, or go back to the home page.
        </p>
        <div className="mt-5 flex justify-center gap-3">
          <Button onClick={() => this.setState({ error: null })}>Try again</Button>
          <Button variant="outline" onClick={() => window.location.assign("/")}>
            Home page
          </Button>
        </div>
      </div>
    );
  }
}

/** An ErrorBoundary that starts fresh on every route change. */
export function RouteErrorBoundary({ children, area }: Props) {
  const { pathname } = useLocation();
  return (
    <ErrorBoundary key={pathname} area={area}>
      {children}
    </ErrorBoundary>
  );
}
