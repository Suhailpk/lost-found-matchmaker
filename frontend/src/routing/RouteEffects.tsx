import { useEffect, useRef, useState } from "react";
import { matchPath, useLocation } from "react-router-dom";
import { formatDocumentTitle } from "../auth/sessionContract";
import { useI18n, type TranslationKey } from "../i18n";
import { ROUTE_CATALOGUE } from "./routeConfig";

const PATH_TITLE_KEYS: Record<string, TranslationKey> = {
  "/": "route.home",
  "/sign-in": "route.signIn",
  "/register": "route.register",
  "/forgot-password": "route.forgotPassword",
  "/password-reset": "route.passwordReset",
  "/staff": "route.staffSelection",
  "/account": "route.account",
  "/owner": "route.owner",
  "/owner/reports/new": "route.ownerReportsNew",
  "/owner/reports": "route.ownerReports",
  "/owner/reports/:reportId": "route.ownerReportDetail",
  "/search": "route.search",
  "/search/match/:itemId": "route.searchMatchDetail",
  "/owner/claims": "route.ownerClaims",
  "/owner/claims/new": "route.ownerClaimsNew",
  "/owner/claims/:claimId": "route.ownerClaimDetail",
  "/owner/handover/:handoverId": "route.ownerHandoverDetail",
  "/owner/recovery": "route.ownerRecovery",
  "/staff/:orgId": "route.staff",
  "/staff/:orgId/inventory": "route.staffInventory",
  "/staff/:orgId/inventory/new": "route.staffInventoryNew",
  "/staff/:orgId/inventory/:itemId": "route.staffInventoryDetail",
  "/staff/:orgId/claims": "route.staffClaims",
  "/staff/:orgId/claims/:claimId": "route.staffClaimDetail",
  "/staff/:orgId/handovers": "route.staffHandovers",
  "/staff/:orgId/handovers/:handoverId/release": "route.staffHandoverRelease",
};

function resolveRouteTitle(
  pathname: string,
  t: (key: TranslationKey, vars?: Record<string, string | number>) => string,
): string {
  const matched = ROUTE_CATALOGUE.find((route) =>
    Boolean(matchPath({ path: route.path, end: true }, pathname)),
  );
  if (matched) {
    const key = PATH_TITLE_KEYS[matched.path];
    return key ? t(key) : matched.title;
  }
  if (pathname.startsWith("/__dev/diagnostics")) return t("route.devDiagnostics");
  if (pathname.startsWith("/__dev/preview/owner")) return t("route.devOwner");
  if (pathname.startsWith("/__dev/preview/staff")) return t("route.devStaff");
  if (pathname === "/staff") return t("route.staffSelection");
  return t("route.notFound");
}

/**
 * Updates document.title, announces client-side route navigation cleanly to
 * screen readers, and manages scroll / anchor navigation across SPA transitions.
 */
export function RouteEffects() {
  const location = useLocation();
  const { t } = useI18n();
  const isFirstRender = useRef(true);
  const [announcement, setAnnouncement] = useState("");

  useEffect(() => {
    const title = resolveRouteTitle(location.pathname, t);
    document.title = formatDocumentTitle(title);

    if (isFirstRender.current) {
      isFirstRender.current = false;
    } else {
      setAnnouncement(t("route.navigatedTo", { title }));
      if (location.hash) {
        const target = document.getElementById(location.hash.slice(1));
        if (target) {
          target.scrollIntoView();
          return;
        }
      }
      window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    }
  }, [location.pathname, location.hash, t]);

  return (
    <div aria-live="polite" aria-atomic="true" className="sr-only">
      {announcement}
    </div>
  );
}
