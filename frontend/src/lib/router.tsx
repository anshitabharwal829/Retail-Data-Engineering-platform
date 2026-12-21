import { useEffect, useState, type AnchorHTMLAttributes, type MouseEvent } from "react";

/** Tiny client-side router (no dependency): the site has only a few pages. */
export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const on = () => setPath(window.location.pathname);
    window.addEventListener("popstate", on);
    return () => window.removeEventListener("popstate", on);
  }, []);
  return path.replace(/\/+$/, "") || "/";
}

export function navigate(to: string): void {
  window.history.pushState({}, "", to);
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

/** In-app link; external targets (e.g. /store/, /docs) are normal page loads. */
export function Link({ to, children, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  const internal = to === "/" || to === "/dashboard" || to === "/how-it-works";
  const onClick = (e: MouseEvent<HTMLAnchorElement>) => {
    if (!internal || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    navigate(to);
  };
  return <a href={to} onClick={onClick} {...rest}>{children}</a>;
}
