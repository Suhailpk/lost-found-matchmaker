import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import type { SessionState } from "../auth/sessionContract";
import { LoadingSpinner } from "../components";
import { OwnerShell, PublicShell, StaffShell } from "../layouts";
import { NotFoundPage } from "../pages/NotFoundPage";
import { PublicLandingPage } from "../pages/PublicLandingPage";
import { AccountPage, ForgotPasswordPage, PasswordResetPage, RegistrationPage, SignInPage, StaffSelectionPage } from "../pages/AuthPages";
import { WorkspacePlaceholderPage } from "../pages/WorkspacePlaceholderPage";
import { ProtectedRoute } from "./ProtectedRoute";
import { RouteEffects } from "./RouteEffects";

const DevDiagnosticsPage = import.meta.env.DEV
  ? lazy(() =>
      import("../dev/DevDiagnosticsPage").then((m) => ({
        default: m.DevDiagnosticsPage,
      })),
    )
  : null;
const DevOwnerShellPreview = import.meta.env.DEV
  ? lazy(() =>
      import("../dev/DevShellPreviews").then((m) => ({
        default: m.DevOwnerShellPreview,
      })),
    )
  : null;
const DevStaffShellPreview = import.meta.env.DEV
  ? lazy(() =>
      import("../dev/DevShellPreviews").then((m) => ({
        default: m.DevStaffShellPreview,
      })),
    )
  : null;

export interface AppRoutesProps {
  session: SessionState;
}

function ScopedStaffShell({ session }: AppRoutesProps) {
  const { orgId } = useParams();
  const organization = session.status === "authenticated"
    ? session.capabilities.organizations.find(org => org.publicId.toLowerCase() === orgId?.toLowerCase())
    : undefined;
  return <StaffShell organizationLabel={organization?.name} />;
}

export function AppRoutes({ session }: AppRoutesProps) {
  return (
    <>
      <RouteEffects />
      <Routes>
        {/* Public & Guest Routes */}
        <Route element={<PublicShell session={session} />}>
          <Route path="/" element={<PublicLandingPage signedIn={session.status === "authenticated"} />} />
          <Route path="/sign-in" element={<SignInPage />} />
          <Route path="/register" element={<RegistrationPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/password-reset" element={<PasswordResetPage />} />
          {import.meta.env.DEV && DevDiagnosticsPage && (
            <Route
              path="/__dev/diagnostics"
              element={
                <Suspense fallback={<LoadingSpinner label="Loading diagnostics..." />}>
                  <DevDiagnosticsPage />
                </Suspense>
              }
            />
          )}
        </Route>

        {/* Dev-only Shell Previews (statically tree-shaken in production build) */}
        {import.meta.env.DEV && DevOwnerShellPreview && DevStaffShellPreview && (
          <>
            <Route
              path="/__dev/preview/owner"
              element={
                <Suspense fallback={<LoadingSpinner label="Loading preview..." />}>
                  <DevOwnerShellPreview />
                </Suspense>
              }
            />
            <Route
              path="/__dev/preview/staff"
              element={
                <Suspense fallback={<LoadingSpinner label="Loading preview..." />}>
                  <DevStaffShellPreview />
                </Suspense>
              }
            />
          </>
        )}

        {/* Owner & Account Authenticated Routes (Fail Closed until Phase 5.4+ capabilities) */}
        <Route
          element={
            <ProtectedRoute access="owner" session={session}>
              <OwnerShell
                accountLabel={
                  session.status === "authenticated"
                    ? session.user.displayName
                    : "Account"
                }
              />
            </ProtectedRoute>
          }
        >
          <Route path="/account" element={<AccountPage />} />
          <Route path="/staff" element={<StaffSelectionPage />} />
          <Route
            path="/owner"
            element={
              <WorkspacePlaceholderPage
                title="Owner overview"
                phase="5.5"
                description="Your lost-item reports, active claims, and search shortcuts."
              />
            }
          />
          <Route
            path="/owner/reports/new"
            element={
              <WorkspacePlaceholderPage
                title="Submit lost-item report"
                phase="5.5"
                description="Create a structured lost report scoped to eligible custody zones."
              />
            }
          />
          <Route
            path="/owner/reports"
            element={
              <WorkspacePlaceholderPage
                title="My lost-item reports"
                phase="5.5"
                description="View and manage your open, resolved, or withdrawn lost reports."
              />
            }
          />
          <Route
            path="/owner/reports/:reportId"
            element={
              <WorkspacePlaceholderPage
                title="Lost report details"
                phase="5.5"
                description="Inspect, edit, attach private photos, or withdraw an owned lost report."
              />
            }
          />
          <Route
            path="/search"
            element={
              <WorkspacePlaceholderPage
                title="Search recovered archive"
                phase="5.6"
                description="Search eligible found belongings via multilingual text, transient photo, or combined query."
              />
            }
          />
          <Route
            path="/search/match/:itemId"
            element={
              <WorkspacePlaceholderPage
                title="Possible match details"
                phase="5.6"
                description="Inspect verified public projection attributes before submitting an ownership claim."
              />
            }
          />
          <Route
            path="/owner/claims"
            element={
              <WorkspacePlaceholderPage
                title="My ownership claims"
                phase="5.7"
                description="Track verification progress across your submitted claims."
              />
            }
          />
          <Route
            path="/owner/claims/new"
            element={
              <WorkspacePlaceholderPage
                title="Submit ownership claim"
                phase="5.7"
                description="Provide distinguishing evidence for staff verification."
              />
            }
          />
          <Route
            path="/owner/claims/:claimId"
            element={
              <WorkspacePlaceholderPage
                title="Claim verification details"
                phase="5.7"
                description="Inspect claim status and private supporting evidence."
              />
            }
          />
          <Route
            path="/owner/handover/:handoverId"
            element={
              <WorkspacePlaceholderPage
                title="Handover collection details"
                phase="5.10"
                description="View scheduled desk collection instructions."
              />
            }
          />
          <Route
            path="/owner/recovery"
            element={
              <WorkspacePlaceholderPage
                title="Recovery history"
                phase="5.10"
                description="Archive of completed item recoveries."
              />
            }
          />
        </Route>

        {/* Staff Organization-Scoped Routes (Explicit :orgId UUID + capability fail-closed guard) */}
        <Route
          path="/staff/:orgId"
          element={
            <ProtectedRoute access="staff" session={session}>
              <ScopedStaffShell session={session} />
            </ProtectedRoute>
          }
        >
          <Route
            index
            element={
              <WorkspacePlaceholderPage
                title="Staff desk overview"
                phase="5.8"
                description="Organization custody summary and priority claims queue."
              />
            }
          />
          <Route
            path="inventory"
            element={
              <WorkspacePlaceholderPage
                title="Found-item catalog"
                phase="5.8"
                description="Scoped organization inventory table and gallery view."
              />
            }
          />
          <Route
            path="inventory/new"
            element={
              <WorkspacePlaceholderPage
                title="Log found item"
                phase="5.8"
                description="Record recovered belonging intake and custody assignment."
              />
            }
          />
          <Route
            path="inventory/:itemId"
            element={
              <WorkspacePlaceholderPage
                title="Found item record"
                phase="5.8"
                description="Manage item photos, publication review, and custody transfers."
              />
            }
          />
          <Route
            path="claims"
            element={
              <WorkspacePlaceholderPage
                title="Pending ownership claims"
                phase="5.9"
                description="Queue of claims awaiting human verification."
              />
            }
          />
          <Route
            path="claims/:claimId"
            element={
              <WorkspacePlaceholderPage
                title="Verify ownership claim"
                phase="5.9"
                description="Evaluate claimant evidence and resolve competing claims."
              />
            }
          />
          <Route
            path="handovers"
            element={
              <WorkspacePlaceholderPage
                title="Handover tasks"
                phase="5.10"
                description="Manage desk collection appointments."
              />
            }
          />
          <Route
            path="handovers/:handoverId/release"
            element={
              <WorkspacePlaceholderPage
                title="Release verification"
                phase="5.10"
                description="Record identity confirmation and physical item handover."
              />
            }
          />
        </Route>

        {/* Legacy /dev query alias for diagnostics */}
        {import.meta.env.DEV && (
          <Route path="/diagnostics" element={<Navigate to="/__dev/diagnostics" replace />} />
        )}

        {/* Fallback 404 */}
        <Route element={<PublicShell session={session} />}>
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  );
}
