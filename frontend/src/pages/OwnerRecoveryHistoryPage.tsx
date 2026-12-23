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
import {
  claimStatusLabel,
  formatCategoryEnglish,
  formatDateTime,
  pickupStatusLabel,
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/claims/claims.module.css";

type RecoveryFilter = "all" | PickupStatus;

function safeLocation(locationId: string, locations: readonly LostLocationOption[]): string {
  const found = locations.find((l) => l.publicId === locationId);
  if (found) return `${found.label} (${found.organization})`;
  return `Collection site LOC-${locationId.replace(/-/g, "").slice(0, 6).toUpperCase()}`;
}

export function OwnerRecoveryHistoryPage() {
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
        setError("Unable to load your pickup and recovery history right now.");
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
      const loc = safeLocation(p.location, locations);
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
  }, [claimsById, locations, pickups, queryText, reportsById, statusFilter]);

  const latestCompleted = completedPickups[0] ?? null;
  const activeFilters = (statusFilter !== "all" ? 1 : 0) + (queryText.trim() ? 1 : 0);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Owner workspace", onClick: () => navigate("/owner") },
            { label: "Pickups & recovery history" },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              Completed handovers &amp; appointments
            </span>
            <h1 className="type-headline-lg">Pickups &amp; recovery history</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              Track scheduled desk collection appointments and completed returns recorded under your ownership claims. Public item photographs are excluded once items leave public search.
            </p>
          </div>
          <div className={styles.headerActions}>
            <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
              My ownership claims
            </RouterLinkButton>
            <RouterLinkButton to="/search" variant="primary" size="sm">
              AI search
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label="Loading pickup and recovery records" />
      ) : error ? (
        <ErrorState
          eyebrow="Recovery ledger unavailable"
          title="Could not load recovery history"
          description={error}
          onRetry={() => void loadRecoveryHistory()}
        />
      ) : pickups.length === 0 && fulfilledClaims.length === 0 ? (
        <EmptyState
          eyebrow="Recovery archive"
          title="No pickup appointments or completed recoveries yet"
          description="Once an ownership claim is approved and custody staff schedule a desk handover, your collection details and completed recovery history appear here."
          icon="check-circle"
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/owner/claims" variant="primary" size="sm">
                View my claims
              </RouterLinkButton>
              <RouterLinkButton to="/search" variant="secondary" size="sm">
                Search recovered items
              </RouterLinkButton>
            </div>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          {/* Latest Completed Recovery Card (if present on loaded page) */}
          {latestCompleted && (
            <section className={styles.archivalPanel} aria-labelledby="latest-recovery-heading">
              <div className={styles.eyebrowRow}>
                <StatusBadge label="Recovery completed" tone="success" icon="check-circle" />
                <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                  {shortRef("PKP", latestCompleted.publicId)} · {shortRef("CLM", latestCompleted.claim)}
                </span>
              </div>
              <h2 id="latest-recovery-heading" className="type-headline-md">
                Together again.
              </h2>
              <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                Confirmed return completed on{" "}
                <strong>
                  {latestCompleted.completedAt
                    ? formatDateTime(latestCompleted.completedAt)
                    : formatDateTime(latestCompleted.scheduledFor)}
                </strong>{" "}
                at <strong>{safeLocation(latestCompleted.location, locations)}</strong>.
              </p>
              <div className={styles.actionGroup}>
                <RouterLinkButton
                  to={`/owner/handover/${latestCompleted.publicId}`}
                  variant="primary"
                  size="sm"
                >
                  View handover receipt details
                </RouterLinkButton>
                <RouterLinkButton
                  to={`/owner/claims/${latestCompleted.claim}`}
                  variant="secondary"
                  size="sm"
                >
                  Inspect fulfilled claim
                </RouterLinkButton>
              </div>
            </section>
          )}

          {/* Active Scheduled Collection Notice */}
          {scheduledPickups.length > 0 && (
            <section aria-label="Upcoming scheduled pickups" className={styles.stackSm}>
              <h2 className="sr-only">Scheduled collection appointments</h2>
              {scheduledPickups.map((sp) => (
                <Alert
                  key={sp.publicId}
                  tone="info"
                  title={`Scheduled collection · ${shortRef("PKP", sp.publicId)}`}
                  actions={
                    <RouterLinkButton to={`/owner/handover/${sp.publicId}`} variant="secondary" size="sm">
                      Open pickup details
                    </RouterLinkButton>
                  }
                >
                  <span>
                    Appointment on <strong>{formatDateTime(sp.scheduledFor)}</strong> at{" "}
                    <strong>{safeLocation(sp.location, locations)}</strong> (Claim{" "}
                    {shortRef("CLM", sp.claim)}).
                  </span>
                </Alert>
              ))}
            </section>
          )}

          {/* Full Pickups & Completed Recoveries List */}
          <section className={styles.stackMd} aria-labelledby="recovery-ledger-heading">
            <div className={styles.evidenceHeader}>
              <h2 id="recovery-ledger-heading" className="type-headline-md">
                Handover &amp; recovery ledger ({totalCount} recorded)
              </h2>
              <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                {completedPickups.length} completed on page
              </span>
            </div>

            {totalCount > pickups.length && (
              <Alert tone="info" title="Page-scoped filters">
                <span>
                  Status and text filters apply to the {pickups.length} pickup records loaded on page {page} ({totalCount} total).
                </span>
              </Alert>
            )}

            <FilterControls
              ariaLabel="Filter recovery records"
              activeCount={activeFilters}
              summaryText={`Showing ${filteredPickups.length} of ${pickups.length} records on this page (${totalCount} total)`}
              onReset={() => {
                setStatusFilter("all");
                setQueryText("");
              }}
            >
              <SearchField
                label="Search loaded records"
                placeholder="Search PKP ref, CLM ref, ITM ref, desk, or report details..."
                value={queryText}
                onChange={setQueryText}
              />
              <div className={styles.stackSm}>
                <span className="type-label-sm">Pickup state</span>
                <div className={styles.chipStrip} role="group" aria-label="Filter pickups by state">
                  {(
                    [
                      { id: "all", label: "All pickups" },
                      { id: "completed", label: "Completed recoveries" },
                      { id: "scheduled", label: "Scheduled" },
                      { id: "cancelled", label: "Cancelled" },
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
                eyebrow="Filtered history"
                title="No pickup records on this page match your filter"
                description="Reset filters or inspect another page."
                icon="filter-off"
              />
            ) : (
              <div className={styles.stackMd}>
                {filteredPickups.map((pickup) => {
                  const pBadge = pickupStatusLabel(pickup.status);
                  const claim = claimsById[pickup.claim];
                  const cBadge = claim ? claimStatusLabel(claim.status) : null;
                  const report = claim?.lostReport ? reportsById[claim.lostReport] : undefined;
                  const headingTitle = report
                    ? `${formatCategoryEnglish(report.category, categories)} — ${report.descriptionEn || report.descriptionMl}`
                    : claim
                      ? `Claimed item ${shortRef("ITM", claim.foundItem)}`
                      : `Handover for ${shortRef("CLM", pickup.claim)}`;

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
                            {cBadge && <StatusBadge label={`Claim: ${cBadge.label}`} tone={cBadge.tone} />}
                          </div>
                        </div>
                      }
                      footer={
                        <div className={styles.evidenceHeader} style={{ width: "100%" }}>
                          <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                            {pickup.completedAt
                              ? `Returned ${formatDateTime(pickup.completedAt)}`
                              : `Scheduled ${formatDateTime(pickup.scheduledFor)}`}
                          </span>
                          <div className={styles.actionGroup}>
                            <RouterLinkButton
                              to={`/owner/handover/${pickup.publicId}`}
                              variant="secondary"
                              size="sm"
                            >
                              Handover details
                            </RouterLinkButton>
                            <Link to={`/owner/claims/${pickup.claim}`} className={styles.inlineLink}>
                              Claim record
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
                          Collection desk: {safeLocation(pickup.location, locations)}
                        </p>
                        {report && (
                          <p className="type-body-sm" style={{ margin: 0 }}>
                            Linked report <Link to={`/owner/reports/${report.publicId}`} className={styles.inlineLink}>{shortRef("RPT", report.publicId)}</Link> ({report.status})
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
