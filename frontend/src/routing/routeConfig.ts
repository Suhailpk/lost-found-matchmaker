import type { RouteAccessLevel } from "../auth/sessionContract";

export interface RouteMeta {
  path: string;
  title: string;
  access: RouteAccessLevel;
  description: string;
  targetPhase: string;
}

/** Canonical feature and authentication route templates matching docs/frontend/ROUTE_MAP.md */
export const ROUTE_CATALOGUE: readonly RouteMeta[] = [
  {
    path: "/",
    title: "Home",
    access: "public",
    description: "Public landing page, multilingual recovery workflow, and privacy summary.",
    targetPhase: "5.3",
  },
  {
    path: "/sign-in",
    title: "Sign in",
    access: "guest_or_auth",
    description: "Session sign-in entry.",
    targetPhase: "5.4",
  },
  { path: "/register", title: "Create account", access: "guest_or_auth", description: "Owner registration", targetPhase: "5.4" },
  { path: "/forgot-password", title: "Recover account", access: "guest_or_auth", description: "Request a recovery link", targetPhase: "5.4" },
  { path: "/password-reset", title: "Reset password", access: "guest_or_auth", description: "Confirm recovery", targetPhase: "5.4" },
  { path: "/staff", title: "Choose archive desk", access: "owner", description: "Select a verified operational organization", targetPhase: "5.4" },
  {
    path: "/account",
    title: "Account settings",
    access: "owner",
    description: "Signed-in profile preferences and session controls.",
    targetPhase: "5.4",
  },
  {
    path: "/owner",
    title: "Owner overview",
    access: "owner",
    description: "Owner workspace overview, recent lost reports, and active claims.",
    targetPhase: "5.5",
  },
  {
    path: "/owner/reports/new",
    title: "Submit lost report",
    access: "owner",
    description: "Create a structured lost-item report with eligible custody zones.",
    targetPhase: "5.5",
  },
  {
    path: "/owner/reports",
    title: "My lost reports",
    access: "owner",
    description: "Paginated owner lost-item reports.",
    targetPhase: "5.5",
  },
  {
    path: "/owner/reports/:reportId",
    title: "Lost report details",
    access: "owner",
    description: "View, update, withdraw, or resolve an owned lost report.",
    targetPhase: "5.5",
  },
  {
    path: "/search",
    title: "Search recovered archive",
    access: "owner",
    description: "Multimodal English/Malayalam/Manglish text, photo, and combined matching.",
    targetPhase: "5.6",
  },
  {
    path: "/search/match/:itemId",
    title: "Possible match details",
    access: "owner",
    description: "Live public projection inspection prior to claim submission.",
    targetPhase: "5.6",
  },
  {
    path: "/owner/claims",
    title: "My claims",
    access: "owner",
    description: "Owner-submitted ownership claims and verification status.",
    targetPhase: "5.7",
  },
  {
    path: "/owner/claims/new",
    title: "Submit ownership claim",
    access: "owner",
    description: "Submit private ownership evidence against an eligible public item.",
    targetPhase: "5.7",
  },
  {
    path: "/owner/claims/:claimId",
    title: "Claim details",
    access: "owner",
    description: "Track submitted claim verification status and private evidence attachments.",
    targetPhase: "5.7",
  },
  {
    path: "/owner/handover/:handoverId",
    title: "Handover details",
    access: "owner",
    description: "Scheduled item handover confirmation and desk instructions.",
    targetPhase: "5.10",
  },
  {
    path: "/owner/recovery",
    title: "Recovery history",
    access: "owner",
    description: "Completed item recovery records.",
    targetPhase: "5.10",
  },
  {
    path: "/staff/:orgId",
    title: "Staff desk overview",
    access: "staff",
    description: "Organization-scoped archive desk summary.",
    targetPhase: "5.8",
  },
  {
    path: "/staff/:orgId/inventory",
    title: "Found-item catalog",
    access: "staff",
    description: "Organization inventory table and sanitized photo gallery.",
    targetPhase: "5.8",
  },
  {
    path: "/staff/:orgId/inventory/new",
    title: "Log found item",
    access: "staff",
    description: "Direct custody intake and found-report receipt.",
    targetPhase: "5.8",
  },
  {
    path: "/staff/:orgId/inventory/:itemId",
    title: "Found item record",
    access: "staff",
    description: "Staff custody detail, photos, publication review, and transfer.",
    targetPhase: "5.8",
  },
  {
    path: "/staff/:orgId/claims",
    title: "Pending claims queue",
    access: "staff",
    description: "Staff queue of submitted ownership claims requiring verification.",
    targetPhase: "5.9",
  },
  {
    path: "/staff/:orgId/claims/:claimId",
    title: "Verify ownership claim",
    access: "staff",
    description: "Human ownership verification and competing claims review.",
    targetPhase: "5.9",
  },
  {
    path: "/staff/:orgId/handovers",
    title: "Handover tasks",
    access: "staff",
    description: "Desk handover appointments and scheduling.",
    targetPhase: "5.10",
  },
  {
    path: "/staff/:orgId/handovers/:handoverId/release",
    title: "Release verification",
    access: "staff",
    description: "In-person identity confirmation and physical item release.",
    targetPhase: "5.10",
  },
];

export const DEV_TOOL_ROUTES = {
  galleryQuery: "/?gallery=1",
  diagnostics: "/__dev/diagnostics",
  diagnosticsQuery: "/?diagnostics=1",
  ownerPreview: "/__dev/preview/owner",
  staffPreview: "/__dev/preview/staff",
} as const;
