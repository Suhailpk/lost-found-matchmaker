import { useEffect, useRef, useState } from "react";
import { matchPath, useLocation } from "react-router-dom";
import { formatDocumentTitle } from "../auth/sessionContract";
import { ROUTE_CATALOGUE } from "./routeConfig";

function resolveRouteTitle(pathname: string): string {
  const matched = ROUTE_CATALOGUE.find((route) =>
    Boolean(matchPath({ path: route.path, end: true }, pathname)),
  );
  if (matched) return matched.title;
  if (pathname.startsWith("/__dev/diagnostics")) return "Development Diagnostics";
  if (pathname.startsWith("/__dev/preview/owner")) return "Owner Layout Preview";
  if (pathname.startsWith("/__dev/preview/staff")) return "Staff Layout Preview";
  if (pathname === "/staff") return "Staff Workspace Selection";
  return "Page not found";
}

/**
 * Updates document.title, announces client-side route navigation cleanly to
 * screen readers, and manages scroll / anchor navigation across SPA transitions.
 */
export function RouteEffects() {
  const location = useLocation();
  const isFirstRender = useRef(true);
  const [announcement, setAnnouncement] = useState("");

  useEffect(() => {
    const title = resolveRouteTitle(location.pathname);
    document.title = formatDocumentTitle(title);

    if (isFirstRender.current) {
      isFirstRender.current = false;
    } else {
      setAnnouncement(`Navigated to ${title}`);
      if (location.hash) {
        const target = document.getElementById(location.hash.slice(1));
        if (target) {
          target.scrollIntoView();
          return;
        }
      }
      window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    }
  }, [location.pathname, location.hash]);

  return (
    <div aria-live="polite" aria-atomic="true" className="sr-only">
      {announcement}
    </div>
  );
}
