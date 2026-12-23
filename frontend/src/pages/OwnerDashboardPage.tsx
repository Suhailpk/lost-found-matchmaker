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
import { shortRef } from "../features/owner/reportPresentation";
import {
  localizedCategoryById,
  localizedClaimStatusBadge,
  localizedDateRange,
  localizedLocationById,
  localizedPickupStatusLabel,
  localizedReportHeading,
  localizedReportStatusBadge,
  useI18n,
} from "../i18n";

export function OwnerDashboardPage() {
  const { locale, t, translateDynamicKey, formatShortDate, formatNumber } = useI18n();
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

  const tRef = useRef(t);
  tRef.current = t;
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
          : tRef.current("owner.dash.unableReportsErr"),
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
          : tRef.current("owner.dash.unableClaimsErr"),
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
          <span className={styles.eyebrow}>{t("owner.dash.overviewEyebrow")}</span>
          <h1 id="owner-welcome-heading" className="type-headline-lg">
            {t("owner.dash.welcome", { name: greetingName })}
          </h1>
          <p className="type-body-md muted">
            {t("owner.dash.subtitle")}
          </p>
          <div className={styles.actionRow}>
            <RouterLinkButton
              to="/search"
              variant="primary"
              size="lg"
              leftIcon={<Icon name="search" size={18} />}
            >
              {t("owner.dash.searchArchive")}
            </RouterLinkButton>
            <RouterLinkButton
              to="/owner/reports/new"
              variant="secondary"
              size="lg"
              leftIcon={<Icon name="plus" size={18} />}
            >
              {t("owner.dash.newReport")}
            </RouterLinkButton>
          </div>
        </div>

        <div className={styles.modeColumn}>
          <span className="type-label-sm muted" style={{ textTransform: "uppercase" }}>
            {t("owner.dash.chooseModeLabel")}
          </span>
          <Link to="/search?mode=text" className={styles.modeLink}>
            <span className={styles.modeLinkInner}>
              <Icon name="notes" size={20} style={{ color: "var(--color-primary)" }} />
              <span className="type-label-lg">{t("owner.dash.modeText")}</span>
            </span>
            <Icon name="chevron-right" size={18} />
          </Link>
          <Link to="/search?mode=image" className={styles.modeLink}>
            <span className={styles.modeLinkInner}>
              <Icon name="photo" size={20} style={{ color: "var(--color-primary)" }} />
              <span className="type-label-lg">{t("owner.dash.modePhoto")}</span>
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
              {t("owner.dash.reportsHeading")}
            </h2>
            <Link to="/owner/reports" className={styles.textLink}>
              {t("owner.dash.viewAllReports")}
            </Link>
          </div>

          {loading ? (
            <div className={styles.reportList} aria-label={t("owner.dash.loadingReportsAria")}>
              <Skeleton variant="card" count={2} label={t("owner.dash.loadingReportsLabel")} />
            </div>
          ) : reportsError ? (
            <ErrorState
              eyebrow={t("owner.dash.reportsUnavailable")}
              title={t("owner.dash.reportsLoadFail")}
              description={reportsError}
              onRetry={() => void loadWorkspace()}
            />
          ) : featuredReports.length === 0 ? (
            <EmptyState
              eyebrow={t("owner.dash.emptyReportsEyebrow")}
              title={t("owner.dash.noReports")}
              description={t("owner.dash.noReportsDesc")}
              icon="notes"
              actions={
                <RouterLinkButton
                  to="/owner/reports/new"
                  variant="primary"
                  leftIcon={<Icon name="plus" size={16} />}
                >
                  {t("owner.dash.firstReportCta")}
                </RouterLinkButton>
              }
            />
          ) : (
            <>
              <div className={styles.summaryStrip} aria-label={t("owner.dash.statusCountsAria")}>
                <StatusBadge label={t("owner.dash.totalBadge", { count: formatNumber(totalReportsCount) })} tone="neutral" icon="inbox" />
                <StatusBadge label={t("owner.dash.openBadge", { count: formatNumber(openCount) })} tone="info" />
                {draftCount > 0 && <StatusBadge label={t("owner.dash.draftBadge", { count: formatNumber(draftCount) })} tone="neutral" icon="clock" />}
                {resolvedCount > 0 && <StatusBadge label={t("owner.dash.resolvedBadge", { count: formatNumber(resolvedCount) })} tone="success" />}
              </div>

              <div className={styles.reportList}>
                {featuredReports.map((report) => {
                  const badge = localizedReportStatusBadge(report.status, translateDynamicKey);
                  const locSummary =
                    report.locations.length > 0
                      ? report.locations
                          .map((l) => localizedLocationById(l.publicId, locations, t))
                          .join(" · ")
                      : t("owner.dash.noLocationSelected");

                  return (
                    <article key={report.publicId} className={styles.reportCard}>
                      <div className={styles.reportCardMain}>
                        <div className={styles.reportMetaRow}>
                          <span className="type-mono-sm muted">
                            {shortRef("RPT", report.publicId)}
                          </span>
                          <StatusBadge label={badge.label} tone={badge.tone} />
                          <span className="type-body-sm muted">
                            {localizedCategoryById(report.category, categories, locale, t)}
                          </span>
                        </div>
                        <h3 className={["type-title-md", styles.wrapText].join(" ")}>
                          {localizedReportHeading(report, categories, locale, t)}
                        </h3>
                        {report.descriptionMl && (
                          <p lang="ml" className={["type-body-sm muted", styles.wrapText].join(" ")}>
                            {report.descriptionMl}
                          </p>
                        )}
                        <p className="type-body-sm muted">
                          {locSummary} · {localizedDateRange(report.lostFrom, report.lostUntil, locale, t)}
                        </p>
                      </div>

                      <div className={styles.reportActions}>
                        <RouterLinkButton
                          to={`/owner/reports/${report.publicId}`}
                          variant="secondary"
                          size="sm"
                        >
                          {t("owner.dash.inspect")}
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
              {t("owner.dash.claimsAndPickups")}
            </h2>
            <Link to="/owner/claims" className={styles.textLink}>
              {t("owner.dash.claimHistory")}
            </Link>
          </div>

          {loading ? (
            <Skeleton variant="card" count={1} label={t("owner.dash.loadingClaim")} />
          ) : claimsError ? (
            <Alert tone="warning" title={t("owner.dash.claimUnavailable")}>
              <span>{claimsError}</span>
              <div style={{ marginTop: "var(--space-sm)" }}>
                <Button variant="secondary" size="sm" onClick={() => void loadWorkspace()}>
                  {t("owner.dash.retry")}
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
                    label={localizedClaimStatusBadge(latestClaim.status, translateDynamicKey).label}
                    tone={localizedClaimStatusBadge(latestClaim.status, translateDynamicKey).tone}
                  />
                </div>
              }
              footer={
                <div className={styles.reportActions}>
                  <RouterLinkButton to={`/owner/claims/${latestClaim.publicId}`} variant="primary" size="sm">
                    {t("owner.dash.inspectRef", { ref: shortRef("CLM", latestClaim.publicId) })}
                  </RouterLinkButton>
                  <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
                    {t("owner.dash.viewAllClaims", { count: formatNumber(claimsCount) })}
                  </RouterLinkButton>
                  {pickupsCount > 0 && (
                    <RouterLinkButton to="/owner/recovery" variant="quiet" size="sm">
                      {t("owner.dash.pickupsChip", { count: formatNumber(pickupsCount) })}
                    </RouterLinkButton>
                  )}
                </div>
              }
            >
              <div className={styles.sectionBlock}>
                <div className={styles.kvRow}>
                  <span className="type-body-sm muted">{t("owner.dash.submittedClaims")}</span>
                  <span className="type-label-lg">{formatNumber(claimsCount)}</span>
                </div>
                <div className={styles.kvRow}>
                  <span className="type-body-sm muted">{t("owner.dash.pickupsCountLabel")}</span>
                  <span className="type-label-lg">{formatNumber(pickupsCount)}</span>
                </div>
                <div className={styles.kvRow}>
                  <span className="type-body-sm muted">{t("owner.dash.latestClaimUpdated")}</span>
                  <span className="type-body-sm">{formatShortDate(latestClaim.updatedAt)}</span>
                </div>
                {nextPickup && (
                  <p className="type-body-sm muted">
                    {t("owner.dash.pickupStatus")}{" "}
                    <Link to={`/owner/handover/${nextPickup.publicId}`} className={styles.textLink}>
                      <strong>{localizedPickupStatusLabel(nextPickup.status, translateDynamicKey)}</strong>
                      {nextPickup.scheduledFor ? ` (${formatShortDate(nextPickup.scheduledFor)})` : ""}
                    </Link>
                  </p>
                )}
              </div>
            </Card>
          ) : (
            <EmptyState
              eyebrow={t("owner.dash.emptyClaimsEyebrow")}
              title={t("owner.dash.noClaims")}
              description={t("owner.dash.noClaimsDesc")}
              icon="shield-check"
              actions={
                <RouterLinkButton to="/search" variant="secondary" size="sm">
                  {t("owner.dash.searchArchive")}
                </RouterLinkButton>
              }
            />
          )}

          <Card variant="low">
            <div className={styles.guidanceRow} style={{ alignItems: "flex-start" }}>
              <Icon name="shield-check" size={18} />
              <p className="type-body-sm muted">
                {t("owner.dash.staffVerifyNote")}
              </p>
            </div>
          </Card>
        </section>
      </div>
    </div>
  );
}
