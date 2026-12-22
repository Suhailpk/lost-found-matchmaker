import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  OwnerApiError,
  listAllLostReports,
  listCategories,
  listLostLocations,
  type CategoryItem,
  type LostLocationOption,
  type LostReport,
  type LostReportStatus,
} from "../api/ownerReportsApi";
import {
  Alert,
  Button,
  EmptyState,
  ErrorState,
  FilterControls,
  Icon,
  Pagination,
  SearchField,
  Skeleton,
  StatusBadge,
} from "../components";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import { PAGINATION_DEFAULTS } from "../tokens/designTokens";
import styles from "../features/owner/owner.module.css";
import {
  formatCategoryLabel,
  formatDateRange,
  formatLocationLabel,
  formatTimestamp,
  reportStatusBadge,
  shortRef,
  summarizeReportHeading,
} from "../features/owner/reportPresentation";

type StatusFilter = "all" | LostReportStatus;

export function OwnerReportsListPage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reports, setReports] = useState<LostReport[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [searchTerm, setSearchTerm] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<number>(PAGINATION_DEFAULTS.defaultPageSize);

  const abortRef = useRef<AbortController | null>(null);

  const loadReports = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const [reportsResult, cats, locs] = await Promise.all([
        listAllLostReports(controller.signal),
        listCategories(controller.signal).catch(() => [] as CategoryItem[]),
        listLostLocations(controller.signal).catch(() => [] as LostLocationOption[]),
      ]);
      if (controller.signal.aborted) return;
      setReports(reportsResult.items);
      setTruncated(reportsResult.truncated);
      setCategories(cats);
      setLocations(locs);
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(
        err instanceof OwnerApiError
          ? err.message
          : "We could not load your lost-item reports.",
      );
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadReports();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadReports]);

  const sortedReports = useMemo(() => {
    return [...reports].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  }, [reports]);

  const counts = useMemo(() => {
    const map: Record<StatusFilter, number> = {
      all: sortedReports.length,
      open: 0,
      draft: 0,
      resolved: 0,
      withdrawn: 0,
      expired: 0,
    };
    for (const r of sortedReports) {
      map[r.status] += 1;
    }
    return map;
  }, [sortedReports]);

  const filteredReports = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();
    return sortedReports.filter((report) => {
      if (statusFilter !== "all" && report.status !== statusFilter) return false;
      if (!query) return true;
      const categoryLabel = formatCategoryLabel(report.category, categories).toLowerCase();
      const locationText = report.locations
        .map((l) => `${formatLocationLabel(l.publicId, locations)} ${l.locationHint}`.toLowerCase())
        .join(" ");
      const ref = shortRef("RPT", report.publicId).toLowerCase();
      return (
        report.descriptionEn.toLowerCase().includes(query) ||
        report.descriptionMl.toLowerCase().includes(query) ||
        categoryLabel.includes(query) ||
        locationText.includes(query) ||
        ref.includes(query)
      );
    });
  }, [sortedReports, statusFilter, searchTerm, categories, locations]);

  const totalPages = Math.max(1, Math.ceil(filteredReports.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pagedReports = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return filteredReports.slice(start, start + pageSize);
  }, [filteredReports, safePage, pageSize]);

  function handleSelectStatus(next: StatusFilter) {
    setStatusFilter(next);
    setPage(1);
  }

  function handleResetFilters() {
    setStatusFilter("all");
    setSearchTerm("");
    setPage(1);
  }

  const tabs: { id: StatusFilter; label: string }[] = [
    { id: "all", label: `All (${counts.all})` },
    { id: "open", label: `Open (${counts.open})` },
    { id: "draft", label: `Draft (${counts.draft})` },
    { id: "resolved", label: `Resolved (${counts.resolved})` },
    { id: "withdrawn", label: `Withdrawn (${counts.withdrawn})` },
    ...(counts.expired > 0 ? [{ id: "expired" as const, label: `Expired (${counts.expired})` }] : []),
  ];

  const activeFiltersCount =
    (statusFilter !== "all" ? 1 : 0) + (searchTerm.trim() ? 1 : 0);

  return (
    <div className={styles.pageCompact}>
      <div className={styles.topBar}>
        <div className={styles.topBarCopy}>
          <h1 className="type-headline-lg">My lost-item reports</h1>
          <p className="type-body-md muted">
            Track items you have reported missing, update drafts or open reports, and manage report status.
          </p>
        </div>

        <RouterLinkButton
          to="/owner/reports/new"
          variant="primary"
          size="lg"
          leftIcon={<Icon name="plus" size={18} />}
        >
          New lost report
        </RouterLinkButton>
      </div>

      {truncated && (
        <Alert tone="info" title="Showing most recent loaded pages">
          Displaying the first {reports.length} reports from the archive. Narrow your filter if you are looking for an older entry.
        </Alert>
      )}

      {loading ? (
        <div className={styles.reportList} aria-label="Loading reports list">
          <Skeleton variant="card" count={3} label="Loading lost reports" />
        </div>
      ) : error ? (
        <ErrorState
          eyebrow="Reports unavailable"
          title="Could not load your reports"
          description={error}
          onRetry={() => void loadReports()}
        />
      ) : reports.length === 0 ? (
        <EmptyState
          eyebrow="My Reports"
          title="You have no lost-item reports"
          description="Create a lost-item report with English, Malayalam, or Manglish details, locations, and optional private reference photos."
          icon="notes"
          actions={
            <RouterLinkButton
              to="/owner/reports/new"
              variant="primary"
              leftIcon={<Icon name="plus" size={16} />}
            >
              Report lost item
            </RouterLinkButton>
          }
        />
      ) : (
        <>
          <div role="tablist" aria-label="Filter reports by status" className={styles.tabRow}>
            {tabs.map((tab) => {
              const selected = statusFilter === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => handleSelectStatus(tab.id)}
                  className={[styles.tabChip, selected ? styles.tabChipActive : ""]
                    .filter(Boolean)
                    .join(" ")}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>

          <FilterControls
            ariaLabel="Search loaded reports"
            activeCount={activeFiltersCount}
            onReset={handleResetFilters}
            summaryText={`${filteredReports.length} of ${reports.length} report${reports.length === 1 ? "" : "s"} shown`}
          >
            <SearchField
              label="Filter by keyword, Malayalam text, category, or location"
              value={searchTerm}
              onChange={(val) => {
                setSearchTerm(val);
                setPage(1);
              }}
              placeholder="e.g. leather wallet, വാലറ്റ്, Library, or RPT-"
            />
          </FilterControls>

          {filteredReports.length === 0 ? (
            <EmptyState
              eyebrow="Filtered view"
              title="No reports match this filter"
              description="Try switching back to All or clearing your keyword filter."
              icon="search-off"
              actions={
                <Button variant="secondary" onClick={handleResetFilters}>
                  Show all reports
                </Button>
              }
            />
          ) : (
            <>
              <section className={styles.reportList} aria-label="Lost-item reports">
                {pagedReports.map((report) => {
                  const badge = reportStatusBadge(report.status);
                  const locationNames =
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
                            {formatCategoryLabel(report.category, categories)}
                          </span>
                          <span className="type-body-sm muted">
                            Logged {formatTimestamp(report.createdAt)}
                          </span>
                        </div>

                        <h2 className={["type-title-lg", styles.wrapText].join(" ")}>
                          {summarizeReportHeading(report, categories)}
                        </h2>

                        {report.descriptionEn && (
                          <p className={["type-body-md muted", styles.wrapText].join(" ")}>
                            {report.descriptionEn}
                          </p>
                        )}
                        {report.descriptionMl && (
                          <p lang="ml" className={["type-body-md muted", styles.wrapText].join(" ")}>
                            {report.descriptionMl}
                          </p>
                        )}

                        <p className="type-body-sm muted">
                          {locationNames} · {formatDateRange(report.lostFrom, report.lostUntil)}
                        </p>
                      </div>

                      <div className={styles.reportActions}>
                        {report.status === "open" && (
                          <RouterLinkButton
                            to={`/search?source=report&report=${report.publicId}`}
                            variant="secondary"
                            size="sm"
                          >
                            Search matches
                          </RouterLinkButton>
                        )}
                        <RouterLinkButton
                          to={`/owner/reports/${report.publicId}`}
                          variant={report.status === "open" ? "primary" : "secondary"}
                          size="sm"
                        >
                          View details
                        </RouterLinkButton>
                      </div>
                    </article>
                  );
                })}
              </section>

              <Pagination
                page={safePage}
                pageSize={pageSize}
                totalItems={filteredReports.length}
                onPageChange={setPage}
                onPageSizeChange={(nextSize) => {
                  setPageSize(nextSize);
                  setPage(1);
                }}
              />
            </>
          )}
        </>
      )}
    </div>
  );
}
