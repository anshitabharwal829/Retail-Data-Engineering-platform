/**
 * Clickstream tracking: one page view per route change, plus how long it was viewed.
 *
 * - A browsing session id lives in localStorage and is replaced after 30 minutes
 *   without activity (the usual web-analytics definition of a session). Every API call
 *   carries it as X-Session-Id, so searches and page views of one visit line up.
 * - UTM tags and the outside referrer are taken from the landing URL only.
 * - The time on the previous page is sent with navigator.sendBeacon when the route
 *   changes or the tab is hidden; beacons survive the page being closed.
 */
import { useEffect, useRef } from "react";
import { useLocation } from "react-router";

import { api } from "@/api/client";

const SESSION_KEY = "rh-session";
const IDLE_MS = 30 * 60 * 1000;

export type PageType = "home" | "category" | "product" | "cart" | "checkout" | "search" | "other";

interface StoredSession {
  id: string;
  seen: number;
}

function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  return "web-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** The current session id, renewed after 30 idle minutes. Calling it counts as activity. */
export function sessionId(now = Date.now()): string {
  let stored: StoredSession | null;
  try {
    stored = JSON.parse(localStorage.getItem(SESSION_KEY) ?? "null");
  } catch {
    stored = null; // not JSON: start a new session
  }
  const id = stored && now - stored.seen < IDLE_MS && /^[A-Za-z0-9_-]{8,64}$/.test(stored.id) ? stored.id : newId();
  try {
    localStorage.setItem(SESSION_KEY, JSON.stringify({ id, seen: now }));
  } catch {
    // storage full or blocked: the id still works for this page
  }
  return id;
}

api.interceptors.request.use((config) => {
  config.headers["X-Session-Id"] = sessionId();
  return config;
});

/** What kind of page a path is, and which one (slug, query or step). */
export function classify(pathname: string, search: string): { page_type: PageType; page_identifier: string | null } {
  const [, first = "", second] = pathname.split("/");
  const decode = (value: string) => {
    try {
      return decodeURIComponent(value);
    } catch {
      return value;
    }
  };
  if (pathname === "/") return { page_type: "home", page_identifier: null };
  if (first === "category" && second) return { page_type: "category", page_identifier: decode(second) };
  if (first === "products") return { page_type: "category", page_identifier: null };
  if (first === "product" && second) return { page_type: "product", page_identifier: decode(second) };
  if (first === "search") return { page_type: "search", page_identifier: new URLSearchParams(search).get("q") };
  if (first === "cart") return { page_type: "cart", page_identifier: null };
  if (first === "checkout") return { page_type: "checkout", page_identifier: null };
  return { page_type: "other", page_identifier: pathname.slice(1, 281) || null };
}

function utm(search: string) {
  const params = new URLSearchParams(search);
  const value = (key: string) => params.get(key)?.slice(0, 100) || null;
  return { utm_source: value("utm_source"), utm_medium: value("utm_medium"), utm_campaign: value("utm_campaign") };
}

interface OpenView {
  id: number;
  session: string;
  started: number;
}

function sendDuration(view: OpenView | null, now = Date.now()) {
  if (!view) return;
  const body = JSON.stringify({ session_id: view.session, duration_seconds: Math.round((now - view.started) / 1000) });
  const url = `/api/v1/events/pageview/${view.id}/duration`;
  const blob = new Blob([body], { type: "application/json" });
  if (!navigator.sendBeacon?.(url, blob)) {
    void fetch(url, { method: "POST", body, headers: { "Content-Type": "application/json" }, keepalive: true }).catch(() => {});
  }
}

/** Record a page view on every storefront route change (admin and seller pages are not shop traffic). */
export function usePageTracking() {
  const location = useLocation();
  const previous = useRef<string | null>(null);
  const open = useRef<OpenView | null>(null);
  const landing = useRef(true);

  useEffect(() => {
    const path = location.pathname + location.search;
    if (path === previous.current) return;
    sendDuration(open.current);
    open.current = null;
    const referrer = landing.current ? document.referrer || null : previous.current;
    const tags = landing.current ? utm(location.search) : { utm_source: null, utm_medium: null, utm_campaign: null };
    landing.current = false;
    previous.current = path;
    if (/^\/(admin|seller)(\/|$)/.test(location.pathname)) return;

    const session = sessionId();
    const started = Date.now();
    api
      .post<{ id: number }>("/events/pageview", {
        session_id: session,
        ...classify(location.pathname, location.search),
        referrer_url: referrer?.slice(0, 500) ?? null,
        ...tags,
      })
      .then(({ data }) => {
        const view = { id: data.id, session, started };
        if (previous.current === path) open.current = view;
        else sendDuration(view); // already navigated away while the request was out
      })
      .catch(() => {}); // tracking must never break the page
  }, [location.pathname, location.search]);

  useEffect(() => {
    const leave = () => {
      if (document.visibilityState === "hidden") {
        sendDuration(open.current);
        open.current = null;
      }
    };
    document.addEventListener("visibilitychange", leave);
    return () => document.removeEventListener("visibilitychange", leave);
  }, []);
}

/** Tell the API which product a search result click opened. */
export function trackSearchClick(searchId: number | null | undefined, productId: number) {
  if (!searchId) return;
  void api.post("/events/search-click", { session_id: sessionId(), search_id: searchId, product_id: productId }).catch(() => {});
}
