import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import {
  OwnerApiError,
  listAllLostReports,
  listCategories,
  listLostLocations,
  listOwnerClaims,
  listOwnerPickups,
  type CategoryItem,
  type LostLocationOption,
  type LostReport,
  type OwnerClaimSummary,
  type OwnerPickupSummary,
} from "../api/ownerReportsApi";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Icon,
  Skeleton,
  StatusBadge,
} from "../components";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/owner/owner.module.css";
import {
  claimStatusLabel,
  formatCategoryEnglish,
  formatDateRange,
  formatLocationLabel,
  formatTimestamp,
  reportStatusBadge,
  shortRef,
  summarizeReportHeading,
} from "../features/owner/reportPresentation";

export function OwnerDashboardPage() {
  const { session } = useAuth();
  const [loading, setLoading] = useState(true);
  const [reportsError, setReportsError] = useState<string | null>(null);
  const [claimsError, setClaimsError] = useState<string | null>(null);

  const [reports, setReports] = useState<LostReport[]>([]);
  const [totalReportsCount, setTotalReportsCount] = useState(0);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);
  const [claims, setClaims] = useState<OwnerClaimSummary[]>([]);
  const [claimsCount, setClaimsCount] = useState(0);
  const [pickups, setPickups] = useState<OwnerPickupSummary[]>([]);
  const [pickupsCount, setPickupsCount] = useState(0);

  const abortRef = useRef<AbortController | null>(null);

  const loadWorkspace = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setReportsError(null);
    setClaimsError(null);

    const [reportsRes, catsRes, locsRes, claimsRes, pickupsRes] = await Promise.allSettled([
      listAllLostReports(controller.signal),
      listCategories(controller.signal),
      listLostLocations(controller.signal),
      listOwnerClaims(controller.signal),
      listOwnerPickups(controller.signal),
    ]);

    if (controller.signal.aborted) return;

    if (reportsRes.status === "fulfilled") {
      setReports(reportsRes.value.items);
      setTotalReportsCount(reportsRes.value.totalCount);
    } else {
      const err = reportsRes.reason;
      setReportsError(
        err instanceof OwnerApiError
          ? err.message
          : "Unable to load your lost-item reports.",
      );
    }

    if (catsRes.status === "fulfilled") setCategories(catsRes.value);
    if (locsRes.status === "fulfilled") setLocations(locsRes.value);

    if (claimsRes.status === "fulfilled") {
      setClaims(claimsRes.value.items);
      setClaimsCount(claimsRes.value.totalCount);
    } else {
      const err = claimsRes.reason;
      setClaimsError(
        err instanceof OwnerApiError
          ? err.message
          : "Unable to load claim activity.",
      );
    }

    if (pickupsRes.status === "fulfilled") {
      setPickups(pickupsRes.value.items);
      setPickupsCount(pickupsRes.value.totalCount);
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    void loadWorkspace();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadWorkspace]);

  const greetingName =
    session.status === "authenticated"
      ? session.user.firstName.trim() || session.user.displayName || session.user.username
      : "Owner";

  const sortedReports = [...reports].sort((a, b) => {
    const rank = (s: LostReport["status"]) => (s === "open" ? 0 : s === "draft" ? 1 : 2);
    const rDiff = rank(a.status) - rank(b.status);
    if (rDiff !== 0) return rDiff;
    return b.createdAt.localeCompare(a.createdAt);
  });

  const featuredReports = sortedReports.slice(0, 4);
  const openCount = reports.filter((r) => r.status === "open").length;
  const draftCount = reports.filter((r) => r.status === "draft").length;
  const resolvedCount = reports.filter((r) => r.status === "resolved").length;
  const sortedClaims = [...claims].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  const latestClaim = sortedClaims[0] ?? null;
  const nextPickup = pickups.find((p) => p.status === "scheduled") ?? pickups[0] ?? null;

  return (
    <div className={styles.page}>
      {/* Welcome Hero & Quick Search Entry */}
      <section className={styles.heroCard} aria-labelledby="owner-welcome-heading">
        <div className={styles.heroCopy}>
          <span className={styles.eyebrow}>Owner overview</span>
          <h1 id="owner-welcome-heading" className="type-headline-lg">
            Welcome back, {greetingName}
          </h1>
          <p className="type-body-md muted">
            Search recovered belongings in custody, file or update your lost-item reports, and follow staff ownership verification.
          </p>
          <div className={styles.actionRow}>
            <RouterLinkButton
              to="/search"
              variant="primary"
              size="lg"
              leftIcon={<Icon name="search" size={18} />}
            >
              Search recovered archive
            </RouterLinkButton>
            <RouterLinkButton
              to="/owner/reports/new"
              variant="secondary"
              size="lg"
              leftIcon={<Icon name="plus" size={18} />}
            >
              Report lost item
            </RouterLinkButton>
          </div>
        </div>

        <div className={styles.modeColumn}>
          <span className="type-label-sm muted" style={{ textTransform: "uppercase" }}>
            Choose a search mode
          </span>
          <Link to="/search?mode=text" className={styles.modeLink}>
            <span className={styles.modeLinkInner}>
              <Icon name="notes" size={20} style={{ color: "var(--color-primary)" }} />
              <span className="type-label-lg">Describe in English, Malayalam, or Manglish</span>
            </span>
            <Icon name="chevron-right" size={18} />
          </Link>
          <Link to="/search?mode=image" className={styles.modeLink}>
            <span className={styles.modeLinkInner}>
              <Icon name="photo" size={20} style={{ color: "var(--color-primary)" }} />
              <span className="type-label-lg">Match using a transient reference photo</span>
            </span>
            <Icon name="chevron-right" size={18} />
          </Link>
        </div>
      </section>

      {/* Two-Column Workspace */}
      <div className={styles.twoCol}>
        {/* Left 7 Columns: Lost-Item Reports */}
        <section className={styles.sectionBlock} aria-labelledby="owner-reports-heading">
          <div className={styles.sectionHeader}>
            <h2 id="owner-reports-heading" className="type-headline-md">
              My lost-item reports
            </h2>
            <Link to="/owner/reports" className={styles.textLink}>
              View all reports
            </Link>
          </div>

          {loading ? (
            <div className={styles.reportList} aria-label="Loading reports">
              <Skeleton variant="card" count={2} label="Loading lost reports" />
            </div>
          ) : reportsError ? (
            <ErrorState
              eyebrow="Reports unavailable"
              title="Could not load lost reports"
              description={reportsError}
              onRetry={() => void loadWorkspace()}
            />
          ) : featuredReports.length === 0 ? (
            <EmptyState
              eyebrow="Lost reports"
              title="No lost-item reports yet"
              description="Filing a report keeps your item description, Malayalam or English details, and search locations ready whenever found belongings are cataloged."
              icon="notes"
              actions={
                <RouterLinkButton
                  to="/owner/reports/new"
                  variant="primary"
                  leftIcon={<Icon name="plus" size={16} />}
                >
                  Submit your first lost report
                </RouterLinkButton>
              }
            />
          ) : (
            <>
              <div className={styles.summaryStrip} aria-label="Report status counts">
                <StatusBadge label={`Total: ${totalReportsCount}`} tone="neutral" icon="inbox" />
                <StatusBadge label={`Open: ${openCount}`} tone="info" />
                {draftCount > 0 && <StatusBadge label={`Draft: ${draftCount}`} tone="neutral" icon="clock" />}
                {resolvedCount > 0 && <StatusBadge label={`Resolved: ${resolvedCount}`} tone="success" />}
              </div>

              <div className={styles.reportList}>
                {featuredReports.map((report) => {
                  const badge = reportStatusBadge(report.status);
                  const locSummary =
                    report.locations.length > 0
                      ? report.locations
                          .map((l) => formatLocationLabel(l.publicId, locations))
                          .join(" · ")
                      : "No location selected yet";

                  return (
                    <article key={report.publicId} className={styles.reportCard}>
                      <div className={styles.reportCardMain}>
                        <div className={styles.reportMetaRow}>
                          <span className="type-mono-sm muted">
                            {shortRef("RPT", report.publicId)}
                          </span>
                          <StatusBadge label={badge.label} tone={badge.tone} />
                          <span className="type-body-sm muted">
                            {formatCategoryEnglish(report.category, categories)}
                          </span>
                        </div>
                        <h3 className={["type-title-md", styles.wrapText].join(" ")}>
                          {summarizeReportHeading(report, categories)}
                        </h3>
                        {report.descriptionMl && (
                          <p lang="ml" className={["type-body-sm muted", styles.wrapText].join(" ")}>
                            {report.descriptionMl}
                          </p>
                        )}
                        <p className="type-body-sm muted">
                          {locSummary} · {formatDateRange(report.lostFrom, report.lostUntil)}
                        </p>
                      </div>

                      <div className={styles.reportActions}>
                        <RouterLinkButton
                          to={`/owner/reports/${report.publicId}`}
                          variant="secondary"
                          size="sm"
                        >
                          Inspect
                        </RouterLinkButton>
                      </div>
                    </article>
                  );
                })}
              </div>
            </>
          )}
        </section>

        {/* Right 5 Columns: Claims & Verification */}
        <section className={styles.sectionBlock} aria-labelledby="owner-claims-heading">
          <div className={styles.sectionHeader}>
            <h2 id="owner-claims-heading" className="type-headline-md">
              Claims &amp; pickups
            </h2>
            <Link to="/owner/claims" className={styles.textLink}>
              Claim history
            </Link>
          </div>

          {loading ? (
            <Skeleton variant="card" count={1} label="Loading claim activity" />
          ) : claimsError ? (
            <Alert tone="warning" title="Claim activity unavailable">
              <span>{claimsError}</span>
              <div style={{ marginTop: "var(--space-sm)" }}>
                <Button variant="secondary" size="sm" onClick={() => void loadWorkspace()}>
                  Retry
                </Button>
              </div>
            </Alert>
          ) : latestClaim ? (
            <Card
              header={
                <div className={styles.reportMetaRow} style={{ justifyContent: "space-between" }}>
                  <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                    {shortRef("CLM", latestClaim.publicId)} · {shortRef("ITM", latestClaim.foundItem)}
                  </span>
                  <StatusBadge
                    label={claimStatusLabel(latestClaim.status).label}
                    tone={claimStatusLabel(latestClaim.status).tone}
                  />
                </div>
              }
              footer={
                <div className={styles.reportActions}>
                  <RouterLinkButton to={`/owner/claims/${latestClaim.publicId}`} variant="primary" size="sm">
                    Inspect {shortRef("CLM", latestClaim.publicId)}
                  </RouterLinkButton>
                  <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
                    View all claims ({claimsCount})
                  </RouterLinkButton>
                  {pickupsCount > 0 && (
                    <RouterLinkButton to="/owner/recovery" variant="quiet" size="sm">
                      Pickups ({pickupsCount})
                    </RouterLinkButton>
                  )}
                </div>
              }
            >
              <div className={styles.sectionBlock}>
                <div className={styles.kvRow}>
                  <span className="type-body-sm muted">Submitted claims</span>
                  <span className="type-label-lg">{claimsCount}</span>
                </div>
                <div className={styles.kvRow}>
                  <span className="type-body-sm muted">Scheduled / recorded pickups</span>
                  <span className="type-label-lg">{pickupsCount}</span>
                </div>
                <div className={styles.kvRow}>
                  <span className="type-body-sm muted">Latest claim updated</span>
                  <span className="type-body-sm">{formatTimestamp(latestClaim.updatedAt)}</span>
                </div>
                {nextPickup && (
                  <p className="type-body-sm muted">
                    Pickup status:{" "}
                    <Link to={`/owner/handover/${nextPickup.publicId}`} className={styles.textLink}>
                      <strong>{nextPickup.status.replace(/_/g, " ")}</strong>
                      {nextPickup.scheduledFor ? ` (${formatTimestamp(nextPickup.scheduledFor)})` : ""}
                    </Link>
                  </p>
                )}
              </div>
            </Card>
          ) : (
            <EmptyState
              eyebrow="Ownership claims"
              title="No submitted claims yet"
              description="When you find a possible match in the recovered archive, inspect its details and submit an explicit ownership claim for staff verification."
              icon="shield-check"
              actions={
                <RouterLinkButton to="/search" variant="secondary" size="sm">
                  Search recovered archive
                </RouterLinkButton>
              }
            />
          )}

          <Card variant="low">
            <div className={styles.guidanceRow} style={{ alignItems: "flex-start" }}>
              <Icon name="shield-check" size={18} />
              <p className="type-body-sm muted">
                All ownership verification is handled by authorized archive staff before any recovered belonging is released.
              </p>
            </div>
          </Card>
        </section>
      </div>
    </div>
  );
}
