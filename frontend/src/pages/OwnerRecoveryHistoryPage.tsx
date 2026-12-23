import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { listAllOwnerClaims, type OwnerClaim } from "../api/claimsApi";
import {
  listAllLostReports,
  listCategories,
  listLostLocations,
  OwnerApiError,
  type CategoryItem,
  type LostLocationOption,
  type LostReport,
} from "../api/ownerReportsApi";
import {
  listOwnerPickupsPage,
  PICKUPS_PAGE_SIZE,
  type PickupRecord,
  type PickupStatus,
} from "../api/pickupsApi";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Card,
  EmptyState,
  ErrorState,
  FilterControls,
  Icon,
  Pagination,
  SearchField,
  Skeleton,
  StatusBadge,
} from "../components";
import { shortRef } from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import {
  localizedCategoryById,
  localizedClaimStatusBadge,
  localizedPickupStatusBadge,
  localizedReportStatusBadge,
  useI18n,
  type TranslationKey,
  type TranslationVars,
} from "../i18n";
import styles from "../features/claims/claims.module.css";

type RecoveryFilter = "all" | PickupStatus;

function safeLocation(
  locationId: string,
  locations: readonly LostLocationOption[],
  t: (key: TranslationKey, vars?: TranslationVars) => string,
): string {
  const found = locations.find((l) => l.publicId === locationId);
  if (found) return `${found.label} (${found.organization})`;
  return t("recovery.siteFallback", { code: `LOC-${locationId.replace(/-/g, "").slice(0, 6).toUpperCase()}` });
}

export function OwnerRecoveryHistoryPage() {
  const { locale, t, translateDynamicKey, biText, formatDateTime } = useI18n();
  const navigate = useNavigate();
  const { session, refresh } = useAuth();

  const [pickups, setPickups] = useState<PickupRecord[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(PICKUPS_PAGE_SIZE);

  const [claims, setClaims] = useState<OwnerClaim[]>([]);
  const [reports, setReports] = useState<LostReport[]>([]);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<RecoveryFilter>("all");
  const [queryText, setQueryText] = useState("");

  const tRef = useRef(t);
  tRef.current = t;
  const abortRef = useRef<AbortController | null>(null);

  const loadRecoveryHistory = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const offset = (page - 1) * pageSize;
      const [pickupsPage, allClaimsRes, reportsRes, catsRes, locsRes] = await Promise.all([
        listOwnerPickupsPage(offset, pageSize, controller.signal),
        listAllOwnerClaims(controller.signal).catch(() => ({
          items: [] as OwnerClaim[],
          totalCount: 0,
          truncated: false,
        })),
        listAllLostReports(controller.signal).catch(() => ({
          items: [] as LostReport[],
          totalCount: 0,
          truncated: false,
        })),
        listCategories(controller.signal).catch(() => [] as CategoryItem[]),
        listLostLocations(controller.signal).catch(() => [] as LostLocationOption[]),
      ]);
      if (controller.signal.aborted) return;

      setPickups(pickupsPage.results);
      setTotalCount(pickupsPage.count);
      setClaims(allClaimsRes.items);
      setReports(reportsRes.items);
      setCategories(catsRes);
      setLocations(locsRes);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setError(err.message);
      } else {
        setError(tRef.current("recovery.loadErr"));
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [page, pageSize, refresh]);

  useEffect(() => {
    if (session.status !== "authenticated") {
      setPickups([]);
      setClaims([]);
      setReports([]);
      setTotalCount(0);
      return;
    }
    void loadRecoveryHistory();
    return () => abortRef.current?.abort();
  }, [loadRecoveryHistory, session.status]);

  const claimsById = useMemo(() => {
    const map: Record<string, OwnerClaim> = {};
    for (const c of claims) map[c.publicId] = c;
    return map;
  }, [claims]);

  const reportsById = useMemo(() => {
    const map: Record<string, LostReport> = {};
    for (const r of reports) map[r.publicId] = r;
    return map;
  }, [reports]);

  const completedPickups = useMemo(
    () => pickups.filter((p) => p.status === "completed"),
    [pickups],
  );
  const scheduledPickups = useMemo(
    () => pickups.filter((p) => p.status === "scheduled"),
    [pickups],
  );
  const fulfilledClaims = useMemo(
    () => claims.filter((c) => c.status === "fulfilled"),
    [claims],
  );

  const filteredPickups = useMemo(() => {
    const q = queryText.trim().toLowerCase();
    return pickups.filter((p) => {
      if (statusFilter !== "all" && p.status !== statusFilter) return false;
      if (!q) return true;
      const claim = claimsById[p.claim];
      const report = claim?.lostReport ? reportsById[claim.lostReport] : undefined;
      const loc = safeLocation(p.location, locations, t);
      const haystack = [
        shortRef("PKP", p.publicId),
        shortRef("CLM", p.claim),
        claim ? shortRef("ITM", claim.foundItem) : "",
        report ? `${shortRef("RPT", report.publicId)} ${report.descriptionEn} ${report.descriptionMl}` : "",
        loc,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [claimsById, locations, pickups, queryText, reportsById, statusFilter, t]);

  const latestCompleted = completedPickups[0] ?? null;
  const activeFilters = (statusFilter !== "all" ? 1 : 0) + (queryText.trim() ? 1 : 0);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("handover.breadWorkspace"), onClick: () => navigate("/owner") },
            { label: t("recovery.bread") },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              {t("recovery.eyebrow")}
            </span>
            <h1 className="type-headline-lg">{t("recovery.title")}</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("recovery.subtitle")}
            </p>
          </div>
          <div className={styles.headerActions}>
            <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
              {t("claimsList.bread")}
            </RouterLinkButton>
            <RouterLinkButton to="/search" variant="primary" size="sm">
              {t("recovery.aiSearch")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label={t("recovery.loadingLabel")} />
      ) : error ? (
        <ErrorState
          eyebrow={t("recovery.errEyebrow")}
          title={t("recovery.errTitle")}
          description={error}
          onRetry={() => void loadRecoveryHistory()}
        />
      ) : pickups.length === 0 && fulfilledClaims.length === 0 ? (
        <EmptyState
          eyebrow={t("recovery.emptyEyebrow")}
          title={t("recovery.emptyTitle")}
          description={t("recovery.emptyDesc")}
          icon="check-circle"
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/owner/claims" variant="primary" size="sm">
                {t("recovery.viewMyClaims")}
              </RouterLinkButton>
              <RouterLinkButton to="/search" variant="secondary" size="sm">
                {t("claimsList.searchItems")}
              </RouterLinkButton>
            </div>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          {/* Signature Latest Completed Recovery Card (only after backend status="completed") */}
          {latestCompleted && (
            <section className={styles.recoverySignatureCard} aria-labelledby="latest-recovery-heading">
              <div className={styles.recoverySignatureTop}>
                <span className={styles.recoveryMedallion} aria-hidden="true">
                  <Icon name="check-circle" size={24} />
                </span>
                <div className={styles.recoverySignatureCopy}>
                  <div className={styles.eyebrowRow}>
                    <StatusBadge label={t("recovery.latestBadge")} tone="success" icon="check-circle" />
                    <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                      {shortRef("PKP", latestCompleted.publicId)} · {shortRef("CLM", latestCompleted.claim)}
                    </span>
                  </div>
                  <h2 id="latest-recovery-heading" className="type-headline-md">
                    {t("recovery.heroCompleted")}
                  </h2>
                  <p className="type-body-md" style={{ color: "var(--color-on-secondary-container)", margin: 0 }}>
                    {t("recovery.heroDetail", {
                      time: latestCompleted.completedAt
                        ? formatDateTime(latestCompleted.completedAt)
                        : formatDateTime(latestCompleted.scheduledFor),
                      desk: safeLocation(latestCompleted.location, locations, t),
                    })}
                  </p>
                </div>
              </div>
              <div className={styles.actionGroup}>
                <RouterLinkButton
                  to={`/owner/handover/${latestCompleted.publicId}`}
                  variant="primary"
                  size="sm"
                >
                  {t("recovery.viewReceipt")}
                </RouterLinkButton>
                <RouterLinkButton
                  to={`/owner/claims/${latestCompleted.claim}`}
                  variant="secondary"
                  size="sm"
                >
                  {t("recovery.inspectClaim")}
                </RouterLinkButton>
              </div>
            </section>
          )}

          {/* Active Scheduled Collection Notice */}
          {scheduledPickups.length > 0 && (
            <section aria-label={t("recovery.upcomingAria")} className={styles.stackSm}>
              <h2 className="sr-only">{t("recovery.upcomingSrHeading")}</h2>
              {scheduledPickups.map((sp) => (
                <Alert
                  key={sp.publicId}
                  tone="info"
                  title={t("recovery.scheduledCardTitle", { pkp: shortRef("PKP", sp.publicId) })}
                  actions={
                    <RouterLinkButton to={`/owner/handover/${sp.publicId}`} variant="secondary" size="sm">
                      {t("recovery.openPickupBtn")}
                    </RouterLinkButton>
                  }
                >
                  <span>
                    {t("recovery.scheduledCardBody", {
                      time: formatDateTime(sp.scheduledFor),
                      desk: safeLocation(sp.location, locations, t),
                      clm: shortRef("CLM", sp.claim),
                    })}
                  </span>
                </Alert>
              ))}
            </section>
          )}

          {/* Full Pickups & Completed Recoveries List */}
          <section className={styles.stackMd} aria-labelledby="recovery-ledger-heading">
            <div className={styles.evidenceHeader}>
              <h2 id="recovery-ledger-heading" className="type-headline-md">
                {t("recovery.ledgerHeading", { count: totalCount })}
              </h2>
              <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                {t("recovery.completedOnPage", { count: completedPickups.length })}
              </span>
            </div>

            {totalCount > pickups.length && (
              <Alert tone="info" title={t("claimsList.pageScopedTitle")}>
                <span>
                  {t("recovery.pageScopedBody", { loaded: pickups.length, page, total: totalCount })}
                </span>
              </Alert>
            )}

            <FilterControls
              ariaLabel={t("recovery.filterAria")}
              activeCount={activeFilters}
              summaryText={t("recovery.filterSummary", {
                shown: filteredPickups.length,
                loaded: pickups.length,
                total: totalCount,
              })}
              onReset={() => {
                setStatusFilter("all");
                setQueryText("");
              }}
            >
              <SearchField
                label={t("recovery.searchLabel")}
                placeholder={t("recovery.searchPlaceholder")}
                value={queryText}
                onChange={setQueryText}
              />
              <div className={styles.stackSm}>
                <span className="type-label-sm">{t("recovery.filterLegend")}</span>
                <div className={styles.chipStrip} role="group" aria-label={t("recovery.filterGroupAria")}>
                  {(
                    [
                      { id: "all", label: t("recovery.filterAll") },
                      { id: "completed", label: t("recovery.filterCompleted") },
                      { id: "scheduled", label: t("recovery.filterScheduled") },
                      { id: "cancelled", label: t("recovery.filterCancelled") },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      aria-pressed={statusFilter === opt.id}
                      className={[
                        styles.filterChip,
                        statusFilter === opt.id ? styles.filterChipActive : "",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                      onClick={() => setStatusFilter(opt.id)}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </FilterControls>

            {filteredPickups.length === 0 ? (
              <EmptyState
                eyebrow={t("recovery.filteredEyebrow")}
                title={t("recovery.filteredTitle")}
                description={t("recovery.filteredDesc")}
                icon="filter-off"
              />
            ) : (
              <div className={styles.stackMd}>
                {filteredPickups.map((pickup) => {
                  const pBadge = localizedPickupStatusBadge(pickup.status, translateDynamicKey);
                  const claim = claimsById[pickup.claim];
                  const cBadge = claim ? localizedClaimStatusBadge(claim.status, translateDynamicKey) : null;
                  const report = claim?.lostReport ? reportsById[claim.lostReport] : undefined;
                  const headingTitle = report
                    ? `${localizedCategoryById(report.category, categories, locale, t)} — ${biText(report.descriptionEn, report.descriptionMl)}`
                    : claim
                      ? t("recovery.claimedItemTitle", { ref: shortRef("ITM", claim.foundItem) })
                      : t("recovery.handoverForClaim", { ref: shortRef("CLM", pickup.claim) });

                  return (
                    <Card
                      key={pickup.publicId}
                      variant={pickup.status === "completed" ? "default" : "low"}
                      header={
                        <div className={styles.evidenceHeader}>
                          <div className={styles.eyebrowRow}>
                            <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                              {shortRef("PKP", pickup.publicId)} · {shortRef("CLM", pickup.claim)}
                            </span>
                            {claim && (
                              <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                                {shortRef("ITM", claim.foundItem)}
                              </span>
                            )}
                          </div>
                          <div className={styles.eyebrowRow}>
                            <StatusBadge label={pBadge.label} tone={pBadge.tone} />
                            {cBadge && <StatusBadge label={t("recovery.claimStatusBadge", { status: cBadge.label })} tone={cBadge.tone} />}
                          </div>
                        </div>
                      }
                      footer={
                        <div className={styles.evidenceHeader} style={{ width: "100%" }}>
                          <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                            {pickup.completedAt
                              ? t("recovery.returnedTime", { time: formatDateTime(pickup.completedAt) })
                              : t("recovery.scheduledTime", { time: formatDateTime(pickup.scheduledFor) })}
                          </span>
                          <div className={styles.actionGroup}>
                            <RouterLinkButton
                              to={`/owner/handover/${pickup.publicId}`}
                              variant="secondary"
                              size="sm"
                            >
                              {t("recovery.handoverDetailsBtn")}
                            </RouterLinkButton>
                            <Link to={`/owner/claims/${pickup.claim}`} className={styles.inlineLink}>
                              {t("recovery.claimRecordLink")}
                            </Link>
                          </div>
                        </div>
                      }
                    >
                      <div className={styles.stackSm}>
                        <h3 className={["type-title-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          {headingTitle}
                        </h3>
                        <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                          {t("recovery.collectionDesk", { desk: safeLocation(pickup.location, locations, t) })}
                        </p>
                        {report && (
                          <p className="type-body-sm" style={{ margin: 0 }}>
                            {t("recovery.linkedReportLabel")}{" "}
                            <Link to={`/owner/reports/${report.publicId}`} className={styles.inlineLink}>{shortRef("RPT", report.publicId)}</Link> ({localizedReportStatusBadge(report.status, translateDynamicKey).label})
                          </p>
                        )}
                      </div>
                    </Card>
                  );
                })}

                <Pagination
                  page={page}
                  pageSize={pageSize}
                  totalItems={totalCount}
                  onPageChange={setPage}
                  onPageSizeChange={(nextSize) => {
                    setPageSize(nextSize);
                    setPage(1);
                  }}
                />
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
