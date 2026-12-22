import { Bell, CheckCheck } from "lucide-react";
import { useNavigate } from "react-router";

import { errorMessage } from "@/api/client";
import { useMarkAllRead, useMarkRead, useNotifications } from "@/api/engagement";
import { NotificationRow } from "@/components/engagement/NotificationBell";
import { FormError } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { LoadingRegion, Skeleton } from "@/components/ui/skeleton";
import type { Notification } from "@/types/engagement";

export default function Notifications() {
  const list = useNotifications(20);
  const markRead = useMarkRead();
  const markAll = useMarkAllRead();
  const navigate = useNavigate();

  if (list.isPending)
    return (
      <LoadingRegion label="Loading notifications">
        <Skeleton className="mb-6 h-9 w-56" />
        <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20 rounded-2xl" />)}</div>
      </LoadingRegion>
    );
  if (list.isError) return <FormError message={errorMessage(list.error)} />;
  const items = list.data.pages.flatMap((p) => p.items);
  const unread = list.data.pages[0]?.unread_count ?? 0;

  function open(n: Notification) {
    if (!n.is_read) markRead.mutate(n.id);
    if (n.link) navigate(n.link);
  }

  return (
    <section className="mx-auto max-w-3xl">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Notifications</h1>
          <p className="text-muted-foreground">{unread ? `${unread} unread` : "You are all caught up"}</p>
        </div>
        {unread > 0 && (
          <Button variant="soft" size="sm" onClick={() => markAll.mutate()} disabled={markAll.isPending}>
            <CheckCheck aria-hidden /> Mark all as read
          </Button>
        )}
      </div>
      {items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-border bg-white p-12 text-center">
          <Bell className="mx-auto size-10 text-slate-300" aria-hidden />
          <p className="mt-3 font-semibold">No notifications yet</p>
          <p className="text-sm text-muted-foreground">Updates about your orders and wishlist will appear here.</p>
        </div>
      ) : (
        <ul className="grid gap-1 rounded-2xl border border-border/70 bg-white p-2 shadow-card">
          {items.map((n) => <li key={n.id}><NotificationRow n={n} onOpen={open} /></li>)}
        </ul>
      )}
      {list.hasNextPage && (
        <div className="mt-6 text-center">
          <Button variant="outline" onClick={() => list.fetchNextPage()} disabled={list.isFetchingNextPage}>
            {list.isFetchingNextPage ? "Loading…" : "Load older"}
          </Button>
        </div>
      )}
    </section>
  );
}
