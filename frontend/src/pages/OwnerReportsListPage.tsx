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
import { formatCategoryLabel, formatLocationLabel, shortRef } from "../features/owner/reportPresentation";
import {
  localizedCategoryById,
  localizedDateRange,
  localizedLocationById,
  localizedReportHeading,
  localizedReportStatusBadge,
  useI18n,
} from "../i18n";

type StatusFilter = "all" | LostReportStatus;

export function OwnerReportsListPage() {
  const { locale, t, tp, translateDynamicKey, formatShortDate, formatNumber } = useI18n();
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

  const tRef = useRef(t);
  tRef.current = t;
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
          : tRef.current("reports.unableListErr"),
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
    { id: "all", label: t("reports.tabAll", { count: formatNumber(counts.all) }) },
    { id: "open", label: t("reports.tabOpen", { count: formatNumber(counts.open) }) },
    { id: "draft", label: t("reports.tabDraft", { count: formatNumber(counts.draft) }) },
    { id: "resolved", label: t("reports.tabResolved", { count: formatNumber(counts.resolved) }) },
    { id: "withdrawn", label: t("reports.tabWithdrawn", { count: formatNumber(counts.withdrawn) }) },
    ...(counts.expired > 0 ? [{ id: "expired" as const, label: t("reports.tabExpired", { count: formatNumber(counts.expired) }) }] : []),
  ];

  const activeFiltersCount =
    (statusFilter !== "all" ? 1 : 0) + (searchTerm.trim() ? 1 : 0);

  return (
    <div className={styles.pageCompact}>
      <div className={styles.topBar}>
        <div className={styles.topBarCopy}>
          <h1 className="type-headline-lg">{t("reports.listTitle")}</h1>
          <p className="type-body-md muted">
            {t("reports.listDesc")}
          </p>
        </div>

        <RouterLinkButton
          to="/owner/reports/new"
          variant="primary"
          size="lg"
          leftIcon={<Icon name="plus" size={18} />}
        >
          {t("reports.newCta")}
        </RouterLinkButton>
      </div>

      {truncated && (
        <Alert tone="info" title={t("reports.truncatedTitle")}>
          {t("reports.truncatedBody", { count: formatNumber(reports.length) })}
        </Alert>
      )}

      {loading ? (
        <div className={styles.reportList} aria-label={t("owner.dash.loadingReportsAria")}>
          <Skeleton variant="card" count={3} label={t("owner.dash.loadingReportsLabel")} />
        </div>
      ) : error ? (
        <ErrorState
          eyebrow={t("owner.dash.reportsUnavailable")}
          title={t("reports.loadErrorTitle")}
          description={error}
          onRetry={() => void loadReports()}
        />
      ) : reports.length === 0 ? (
        <EmptyState
          eyebrow={t("reports.emptyEyebrow")}
          title={t("reports.emptyTitle")}
          description={t("reports.emptyDesc")}
          icon="notes"
          actions={
            <RouterLinkButton
              to="/owner/reports/new"
              variant="primary"
              leftIcon={<Icon name="plus" size={16} />}
            >
              {t("owner.dash.newReport")}
            </RouterLinkButton>
          }
        />
      ) : (
        <>
          <div role="tablist" aria-label={t("reports.filterTabsAria")} className={styles.tabRow}>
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
            ariaLabel={t("reports.searchControlsAria")}
            activeCount={activeFiltersCount}
            onReset={handleResetFilters}
            summaryText={tp("reports.searchSummary", "reports.searchSummaryPlural", reports.length, {
              shown: formatNumber(filteredReports.length),
              total: formatNumber(reports.length),
            })}
          >
            <SearchField
              label={t("reports.searchLabel")}
              value={searchTerm}
              onChange={(val) => {
                setSearchTerm(val);
                setPage(1);
              }}
              placeholder={t("reports.searchPlaceholder")}
            />
          </FilterControls>

          {filteredReports.length === 0 ? (
            <EmptyState
              eyebrow={t("reports.filteredEmptyEyebrow")}
              title={t("reports.filteredEmptyTitle")}
              description={t("reports.filteredEmptyDesc")}
              icon="search-off"
              actions={
                <Button variant="secondary" onClick={handleResetFilters}>
                  {t("reports.showAll")}
                </Button>
              }
            />
          ) : (
            <>
              <section className={styles.reportList} aria-label={t("reports.listAria")}>
                {pagedReports.map((report) => {
                  const badge = localizedReportStatusBadge(report.status, translateDynamicKey);
                  const locationNames =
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
                          <span className="type-body-sm muted">
                            {t("reports.loggedAt", { date: formatShortDate(report.createdAt) })}
                          </span>
                        </div>

                        <h2 className={["type-title-lg", styles.wrapText].join(" ")}>
                          {localizedReportHeading(report, categories, locale, t)}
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
                          {locationNames} · {localizedDateRange(report.lostFrom, report.lostUntil, locale, t)}
                        </p>
                      </div>

                      <div className={styles.reportActions}>
                        {report.status === "open" && (
                          <RouterLinkButton
                            to={`/search?source=report&report=${report.publicId}`}
                            variant="secondary"
                            size="sm"
                          >
                            {t("reports.searchMatches")}
                          </RouterLinkButton>
                        )}
                        <RouterLinkButton
                          to={`/owner/reports/${report.publicId}`}
                          variant={report.status === "open" ? "primary" : "secondary"}
                          size="sm"
                        >
                          {t("reports.viewDetails")}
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
