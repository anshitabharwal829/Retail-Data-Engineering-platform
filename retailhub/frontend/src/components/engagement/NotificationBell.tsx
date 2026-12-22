import { Bell, CheckCheck, PackageCheck, PackageOpen, Sparkles, Tag } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { useMarkAllRead, useMarkRead, useNotifications, useUnreadCount } from "@/api/engagement";
import { Skeleton } from "@/components/ui/skeleton";
import { timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Notification, NotificationType } from "@/types/engagement";

const ICONS: Record<NotificationType, typeof Bell> = {
  order_update: PackageCheck,
  back_in_stock: PackageOpen,
  price_drop: Tag,
  promotion: Sparkles,
  system: Bell,
};

export function NotificationRow({ n, onOpen }: { n: Notification; onOpen: (n: Notification) => void }) {
  const Icon = ICONS[n.type] ?? Bell;
  return (
    <button
      type="button"
      onClick={() => onOpen(n)}
      className={cn(
        "flex w-full items-start gap-3 rounded-xl p-3 text-left transition-colors hover:bg-brand-50 focus-visible:bg-brand-50",
        !n.is_read && "bg-brand-50/50",
      )}
    >
      <span className={cn("grid size-9 shrink-0 place-items-center rounded-xl", n.is_read ? "bg-muted text-slate-500" : "bg-brand text-white")}>
        <Icon className="size-4" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className={cn("text-sm", n.is_read ? "font-medium text-slate-700" : "font-semibold text-ink")}>{n.title}</span>
          {!n.is_read && <span className="size-2 shrink-0 rounded-full bg-accent-hover" aria-label="unread" />}
        </span>
        <span className="mt-0.5 line-clamp-2 block text-xs text-slate-600">{n.message}</span>
        <span className="mt-1 block text-[11px] text-muted-foreground">{timeAgo(n.created_at)}</span>
      </span>
    </button>
  );
}

/** Header bell: unread badge (polled), and a dropdown with the latest few. */
export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const unread = useUnreadCount().data ?? 0;
  const list = useNotifications(6, open);
  const markRead = useMarkRead();
  const markAll = useMarkAllRead();
  const navigate = useNavigate();
  const location = useLocation();
  const panelId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const items = list.data?.pages[0]?.items ?? [];

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  function openOne(n: Notification) {
    if (!n.is_read) markRead.mutate(n.id);
    setOpen(false);
    if (n.link) navigate(n.link);
  }

  return (
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "relative grid size-10 place-items-center rounded-xl text-slate-700 transition-colors hover:bg-brand-50 hover:text-brand-800",
          open && "bg-brand-50 text-brand-800",
        )}
      >
        <Bell className={cn("size-5", unread > 0 && "origin-top animate-wiggle")} aria-hidden />
        {unread > 0 && (
          <span aria-hidden className="absolute right-0.5 top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-sale px-1 text-[11px] font-bold text-white ring-2 ring-white">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div
          id={panelId}
          role="region"
          aria-label="Notifications"
          className="fixed inset-x-4 top-[4.25rem] z-50 animate-toast-in sm:absolute sm:inset-x-auto sm:right-0 sm:top-12 sm:w-96 overflow-hidden rounded-2xl border border-border bg-white shadow-pop"
        >
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <p className="font-bold">Notifications</p>
            {unread > 0 && (
              <button
                type="button"
                onClick={() => markAll.mutate()}
                disabled={markAll.isPending}
                className="flex items-center gap-1 text-xs font-semibold text-brand hover:text-brand-800"
              >
                <CheckCheck className="size-3.5" aria-hidden /> Mark all as read
              </button>
            )}
          </div>
          <div className="max-h-[26rem] overflow-y-auto p-2">
            {list.isPending ? (
              <div className="space-y-2 p-1" aria-hidden>
                {[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 rounded-xl" />)}
              </div>
            ) : items.length === 0 ? (
              <div className="px-4 py-10 text-center">
                <Bell className="mx-auto size-8 text-slate-300" aria-hidden />
                <p className="mt-2 text-sm font-medium">You are all caught up</p>
                <p className="text-xs text-muted-foreground">Order updates will show up here.</p>
              </div>
            ) : (
              <ul className="grid gap-1">
                {items.map((n) => <li key={n.id}><NotificationRow n={n} onOpen={openOne} /></li>)}
              </ul>
            )}
          </div>
          <Link to="/account/notifications" className="block border-t border-border py-3 text-center text-sm font-semibold text-brand hover:bg-brand-50">
            See all notifications
          </Link>
        </div>
      )}
    </div>
  );
}
