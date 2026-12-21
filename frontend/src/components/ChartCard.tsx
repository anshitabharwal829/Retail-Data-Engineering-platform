import type { ReactNode } from "react";
import type { LoadStatus } from "@/lib/types";

interface ChartCardProps {
  title: string;
  status: LoadStatus;
  error?: string | null;
  onRetry?: () => void;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** Card shell with a title and built-in loading / error / empty states. */
export function ChartCard({ title, status, error, onRetry, actions, className = "", children }: ChartCardProps) {
  const headingId = `h-${title.replace(/\s+/g, "-").toLowerCase()}`;
  return (
    <section className={`card chart-card ${className}`} aria-labelledby={headingId} aria-busy={status === "loading"}>
      <header className="card__head">
        <h2 id={headingId} className="card__title">{title}</h2>
        {actions}
      </header>
      <div className="card__body">
        {status === "loading" && <div className="skeleton skeleton--fill" role="status" aria-label={`Loading ${title}`} />}
        {status === "error" && (
          <div className="state" role="alert">
            <p>{error ?? "Something went wrong."}</p>
            {onRetry && <button type="button" className="btn" onClick={onRetry}>Retry</button>}
          </div>
        )}
        {status === "empty" && <div className="state"><p>No data for this selection.</p></div>}
        {status === "ready" && children}
      </div>
    </section>
  );
}
