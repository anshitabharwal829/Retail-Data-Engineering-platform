import { CheckCircle2, X } from "lucide-react";
import { Link } from "react-router";

import { useToasts } from "@/stores/toast";

export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-2 sm:inset-x-auto sm:right-6">
      {toasts.map((t) => (
        <div key={t.id} role="status" className="pointer-events-auto flex w-full max-w-sm animate-toast-in items-start gap-3 rounded-2xl bg-ink p-4 text-white shadow-pop">
          <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-400" aria-hidden />
          <div className="flex-1 text-sm">
            <p className="font-semibold">{t.title}</p>
            {t.description && <p className="text-slate-300">{t.description}</p>}
            {t.action && (
              <Link to={t.action.href} onClick={() => dismiss(t.id)} className="mt-1 inline-block font-semibold text-accent hover:underline">
                {t.action.label}
              </Link>
            )}
          </div>
          <button type="button" onClick={() => dismiss(t.id)} aria-label="Dismiss" className="rounded-md p-0.5 text-slate-400 hover:text-white">
            <X className="size-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
