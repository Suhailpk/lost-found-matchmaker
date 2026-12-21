import { matchPath } from "react-router-dom";
import { ROUTE_CATALOGUE } from "../routing/routeConfig";
import { evaluateRouteAccess, isValidUuid, type SessionState } from "./sessionContract";

export function safeReturnPath(value: string | null, session?: SessionState): string | null {
  if (!value || value.length > 350 || !/^\/[a-zA-Z0-9/-]*$/.test(value) || value.includes("//")) return null;
  for (const route of ROUTE_CATALOGUE) {
    if (route.access !== "owner" && route.access !== "staff") continue;
    const match = matchPath({ path: route.path, end: true }, value);
    if (!match || Object.values(match.params).some(param => !isValidUuid(param))) continue;
    if (session && evaluateRouteAccess({ access: route.access, session, orgId: match.params.orgId }) !== "allow") return null;
    return value;
  }
  return null;
}
