import { Link } from "react-router-dom";
import { Alert, Card, ClaimSummaryCard, StatusBadge } from "../components";
import { OwnerShell, StaffShell } from "../layouts";

/**
 * Isolated dev-only OwnerShell visual preview using synthetic sample fixtures.
 * Never exposed in production builds and never backed by real user or API data.
 */
export function DevOwnerShellPreview() {
  return (
    <OwnerShell previewMode accountLabel="Preview User">
      <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-xl)" }}>
        <Alert tone="info" title="Development Layout Preview">
          Visual layout inspection for OwnerShell using synthetic sample cards.
          Live authentication and owner endpoints remain gated until Phase 5.4+.
        </Alert>

        <Card
          header={
            <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "var(--space-sm)" }}>
              <span className="type-mono-sm" style={{ color: "var(--color-tertiary)" }}>
                OWNER WORKSPACE • LAYOUT PREVIEW
              </span>
              <StatusBadge label="Synthetic Fixture" tone="neutral" />
            </div>
          }
          footer={
            <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--space-md)" }}>
              <Link to="/" className="type-label-lg">
                Return to Landing Page
              </Link>
              <Link to="/__dev/preview/staff" className="type-label-lg">
                Inspect Staff Shell Preview
              </Link>
            </div>
          }
        >
          <h1 className="type-headline-lg">Welcome back (Preview)</h1>
          <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
            Responds with a 72px header bar on desktop/tablet and a 60px top
            header plus fixed 64px 4-item bottom navigation bar on mobile.
          </p>
        </Card>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
            gap: "var(--space-base)",
          }}
        >
          <ClaimSummaryCard
            claimRef="CLM-PREVIEW-01"
            itemTitle="Sample Field Watch (Synthetic)"
            headingAs="h2"
            statusLabel="Under Review"
            statusTone="warning"
            deskLabel="Synthetic Preview Desk"
            updatedLabel="Sample state"
            note="Demonstrates responsive owner claim card layout."
          />
          <ClaimSummaryCard
            claimRef="RPT-PREVIEW-02"
            itemTitle="Sample Leather Wallet (Synthetic)"
            headingAs="h2"
            statusLabel="Open"
            statusTone="info"
            deskLabel="Synthetic Preview Zone"
            updatedLabel="Sample state"
            note="Demonstrates responsive lost-report summary card."
          />
        </div>
      </div>
    </OwnerShell>
  );
}

/**
 * Isolated dev-only StaffShell visual preview using synthetic sample fixtures.
 * Never grants real staff organization access or accesses backend endpoints.
 */
export function DevStaffShellPreview() {
  return (
    <StaffShell previewMode organizationLabel="Sample Preview Organization">
      <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-xl)" }}>
        <Alert tone="info" title="Development Staff Layout Preview">
          Visual layout inspection for StaffShell (260px desktop sidebar + 64px
          header, adapting cleanly to 60px mobile header + 64px bottom nav). All
          shown text is synthetic preview scaffolding.
        </Alert>

        <section aria-labelledby="staff-preview-heading">
          <h1 id="staff-preview-heading" className="type-headline-lg">
            Staff archive desk (Preview)
          </h1>
          <p
            className="type-body-md"
            style={{ color: "var(--color-on-surface-variant)", marginTop: "var(--space-xs)" }}
          >
            Production staff routes validate explicit organization UUIDs and
            verified capabilities from the backend.
          </p>
        </section>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
            gap: "var(--space-base)",
          }}
        >
          <Card padding="compact">
            <span className="type-label-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              IN CUSTODY (SAMPLE)
            </span>
            <span className="type-headline-md">--</span>
          </Card>
          <Card padding="compact">
            <span className="type-label-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              PENDING CLAIMS (SAMPLE)
            </span>
            <span className="type-headline-md">--</span>
          </Card>
        </div>

        <div>
          <Link to="/__dev/preview/owner" className="type-label-lg">
            Inspect Owner Shell Preview
          </Link>
        </div>
      </div>
    </StaffShell>
  );
}
