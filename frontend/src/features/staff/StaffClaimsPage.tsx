import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ACTIVE_CLAIM_STATUSES,
  CLAIMS_PAGE_SIZE,
  listAllStaffClaims,
  listStaffClaimsPage,
  type ClaimStatus,
  type StaffClaim,
} from "../../api/claimsApi";
import { OwnerApiError, type CategoryItem } from "../../api/ownerReportsApi";
import {
  getItem,
  listAssignedLocations,
  listStaffCategories,
  type StaffItem,
  type StaffLocation,
} from "../../api/staffInventoryApi";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Button,
  DataTable,
  type DataTableColumn,
  EmptyState,
  ErrorState,
  FilterControls,
  Icon,
  Pagination,
  SearchField,
  Select,
  Skeleton,
  StatusBadge,
} from "../../components";
import { shortRef } from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import { localizedCategoryTitle, localizedClaimStatusBadge, useI18n } from "../../i18n";
import { ItemStatusBadge, locationName, useOrg } from "./staffShared";
import styles from "../claims/claims.module.css";

type QueueStatusFilter =
  | "all"
  | "active"
  | "submitted"
  | "under_review"
  | "approved"
  | "rejected"
  | "closed";

type ConflictFilter = "all" | "competing" | "single";

interface ConflictSummary {
  totalClaimsForItem: number;
  activeClaimsForItem: number;
}

function matchesStatusFilter(status: ClaimStatus, filter: QueueStatusFilter): boolean {
  switch (filter) {
    case "all":
      return true;
    case "active":
      return ACTIVE_CLAIM_STATUSES.has(status);
    case "closed":
      return status === "withdrawn" || status === "expired" || status === "cancelled" || status === "fulfilled";
    default:
      return status === filter;
  }
}

export function StaffClaimsPage() {
  const { locale, t, translateDynamicKey, biText, formatDateTime } = useI18n();
  const org = useOrg();
  const { session, refresh } = useAuth();

  const [claims, setClaims] = useState<StaffClaim[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(CLAIMS_PAGE_SIZE);

  const [conflictByItem, setConflictByItem] = useState<Record<string, ConflictSummary>>({});
  const [conflictsTruncated, setConflictsTruncated] = useState(false);
  const [itemsById, setItemsById] = useState<Record<string, StaffItem>>({});
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<StaffLocation[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<QueueStatusFilter>("all");
  const [conflictFilter, setConflictFilter] = useState<ConflictFilter>("all");
  const [queryText, setQueryText] = useState("");

  const tRef = useRef(t);
  tRef.current = t;
  const abortRef = useRef<AbortController | null>(null);

  const loadQueue = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const offset = (page - 1) * pageSize;
      const [pageData, allData, catsData, locsData] = await Promise.all([
        listStaffClaimsPage(org, offset, pageSize, controller.signal),
        listAllStaffClaims(org, controller.signal).catch(() => ({
          items: [] as StaffClaim[],
          totalCount: 0,
          truncated: false,
        })),
        listStaffCategories(controller.signal).catch(() => [] as CategoryItem[]),
        listAssignedLocations(org, controller.signal).catch(() => [] as StaffLocation[]),
      ]);

      if (controller.signal.aborted) return;

      setClaims(pageData.results);
      setTotalCount(pageData.count);
      setCategories(catsData);
      setLocations(locsData);

      const conflictSource = allData.items.length > 0 ? allData.items : pageData.results;
      setConflictsTruncated(allData.truncated);
      const nextConflicts: Record<string, ConflictSummary> = {};
      for (const c of conflictSource) {
        const entry = nextConflicts[c.foundItem] ?? {
          totalClaimsForItem: 0,
          activeClaimsForItem: 0,
        };
        entry.totalClaimsForItem += 1;
        if (ACTIVE_CLAIM_STATUSES.has(c.status)) {
          entry.activeClaimsForItem += 1;
        }
        nextConflicts[c.foundItem] = entry;
      }
      setConflictByItem(nextConflicts);

      const uniqueItems = [...new Set(pageData.results.map((c) => c.foundItem))];
      if (uniqueItems.length === 0) {
        setItemsById({});
        return;
      }

      const settledItems = await Promise.allSettled(
        uniqueItems.map((itemId) => getItem(org, itemId, controller.signal)),
      );
      if (controller.signal.aborted) return;

      const nextItems: Record<string, StaffItem> = {};
      settledItems.forEach((entry, idx) => {
        if (entry.status === "fulfilled") {
          nextItems[uniqueItems[idx]] = entry.value;
        }
      });
      setItemsById(nextItems);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setError(err.message);
      } else {
        setError(tRef.current("staffClaims.loadErr"));
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [org, page, pageSize, refresh]);

  useEffect(() => {
    if (session.status !== "authenticated") {
      setClaims([]);
      setItemsById({});
      setConflictByItem({});
      setTotalCount(0);
      return;
    }
    void loadQueue();
    return () => abortRef.current?.abort();
  }, [loadQueue, session.status]);

  const filteredClaims = useMemo(() => {
    const q = queryText.trim().toLowerCase();
    return claims.filter((claim) => {
      if (!matchesStatusFilter(claim.status, statusFilter)) return false;

      const summary = conflictByItem[claim.foundItem];
      const isCompeting = (summary?.activeClaimsForItem ?? 0) > 1 || (summary?.totalClaimsForItem ?? 0) > 1;
      if (conflictFilter === "competing" && !isCompeting) return false;
      if (conflictFilter === "single" && isCompeting) return false;

      if (!q) return true;
      const item = itemsById[claim.foundItem];
      const matchedCat = item ? categories.find((c) => c.publicId === item.category) : undefined;
      const cat = matchedCat ? `${matchedCat.nameEn} ${matchedCat.nameMl ?? ""}` : "";
      const loc = item ? locationName(locations, item.custodyLocation, t) : "";
      const haystack = [
        shortRef("CLM", claim.publicId),
        shortRef("ITM", claim.foundItem),
        claim.publicId,
        claim.foundItem,
        item?.descriptionEn ?? "",
        item?.descriptionMl ?? "",
        cat,
        loc,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [categories, claims, conflictByItem, conflictFilter, itemsById, locations, queryText, statusFilter, t]);

  const activeFilters =
    (statusFilter !== "all" ? 1 : 0) +
    (conflictFilter !== "all" ? 1 : 0) +
    (queryText.trim() ? 1 : 0);

  const columns: DataTableColumn<StaffClaim>[] = [
    {
      key: "claim",
      header: t("staffClaims.colClaim"),
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <Link to={`/staff/${org}/claims/${row.publicId}`} className={styles.inlineLink}>
            <span className="type-mono-sm">{shortRef("CLM", row.publicId)}</span>
          </Link>
          <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            {t("staffClaims.identityWithheld")}
          </span>
        </div>
      ),
    },
    {
      key: "item",
      header: t("staffClaims.colItem"),
      renderCell: (row) => {
        const item = itemsById[row.foundItem];
        const matchedCat = item ? categories.find((c) => c.publicId === item.category) : undefined;
        const cat = matchedCat
          ? localizedCategoryTitle(matchedCat, locale)
          : t("staffClaims.assignedItemFallback");
        const loc = item ? locationName(locations, item.custodyLocation, t) : t("staffClaims.assignedLocFallback");
        const itemDesc = item ? biText(item.descriptionEn, item.descriptionMl) : "";
        return (
          <div className={styles.stackSm}>
            <div className={styles.eyebrowRow}>
              <Link to={`/staff/${org}/inventory/${row.foundItem}`} className={styles.inlineLink}>
                <span className="type-mono-sm">{shortRef("ITM", row.foundItem)}</span>
              </Link>
              {item && <ItemStatusBadge status={item.status} />}
            </div>
            <span className={["type-body-sm", styles.wrapText].join(" ")}>
              {cat}
              {itemDesc ? ` — ${itemDesc}` : ""}
            </span>
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {loc}
            </span>
          </div>
        );
      },
    },
    {
      key: "conflict",
      header: t("staffClaims.colConflict"),
      renderCell: (row) => {
        const summary = conflictByItem[row.foundItem];
        if (!summary || summary.totalClaimsForItem <= 1) {
          return <StatusBadge label={t("staffClaims.singleClaim")} tone="neutral" />;
        }
        return (
          <div className={styles.stackSm}>
            <StatusBadge
              label={
                summary.activeClaimsForItem > 1
                  ? t("staffClaims.activeCompeting", { count: summary.activeClaimsForItem })
                  : t("staffClaims.totalClaimsOnItem", { count: summary.totalClaimsForItem })
              }
              tone={summary.activeClaimsForItem > 1 ? "warning" : "info"}
              icon="alert-triangle"
            />
          </div>
        );
      },
    },
    {
      key: "status",
      header: t("staffClaims.colStatus"),
      renderCell: (row) => {
        const badge = localizedClaimStatusBadge(row.status, translateDynamicKey);
        return <StatusBadge label={badge.label} tone={badge.tone} />;
      },
    },
    {
      key: "updated",
      header: t("staffClaims.colUpdated"),
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <span className="type-body-sm">{formatDateTime(row.updatedAt)}</span>
          <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            {t("staffClaims.filedAt", { time: formatDateTime(row.createdAt) })}
          </span>
        </div>
      ),
    },
    {
      key: "action",
      header: t("staffClaims.colAction"),
      align: "right",
      hideInMobileFields: true,
      renderCell: (row) => (
        <RouterLinkButton
          to={`/staff/${org}/claims/${row.publicId}`}
          variant="primary"
          size="sm"
          rightIcon={<Icon name="chevron-right" size={16} />}
        >
          {t("staffClaims.verifyBtn")}
        </RouterLinkButton>
      ),
    },
  ];

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("staffClaims.breadDash"), href: `/staff/${org}` },
            { label: t("staffClaims.breadClaims") },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              {t("staffClaims.eyebrow")}
            </span>
            <h1 className="type-headline-lg">{t("staffClaims.title")}</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("staffClaims.subtitle")}
            </p>
          </div>
          <div className={styles.headerActions}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="refresh" size={16} />}
              onClick={() => void loadQueue()}
              disabled={loading}
            >
              {t("staffClaims.refreshQueue")}
            </Button>
            <RouterLinkButton to={`/staff/${org}/handovers`} variant="secondary" size="sm">
              {t("staffClaims.handoverTasks")}
            </RouterLinkButton>
            <RouterLinkButton to={`/staff/${org}/inventory`} variant="quiet" size="sm">
              {t("staffClaims.inventoryCatalog")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {(totalCount > claims.length || conflictsTruncated) && (
        <section aria-label={t("staffClaims.scopeTitle")}>
          <h2 className="sr-only">{t("staffClaims.scopeTitle")}</h2>
          <Alert tone="info" title={t("staffClaims.scopeTitle")}>
            <span>
              {t("staffClaims.scopeBody", { loaded: claims.length, page, total: totalCount })}
              {conflictsTruncated ? t("staffClaims.scopeTruncatedSuffix") : ""}
            </span>
          </Alert>
        </section>
      )}

      <FilterControls
        ariaLabel={t("staffClaims.filterAria")}
        activeCount={activeFilters}
        summaryText={t("staffClaims.filterSummary", {
          shown: filteredClaims.length,
          loaded: claims.length,
          total: totalCount,
        })}
        onReset={() => {
          setStatusFilter("all");
          setConflictFilter("all");
          setQueryText("");
        }}
      >
        <SearchField
          label={t("staffClaims.searchLabel")}
          placeholder={t("staffClaims.searchPlaceholder")}
          value={queryText}
          onChange={setQueryText}
        />
        <Select
          label={t("staffClaims.statusLabel")}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as QueueStatusFilter)}
          options={[
            { value: "all", label: t("staffClaims.optAllStatuses") },
            { value: "active", label: t("staffClaims.optActive") },
            { value: "submitted", label: translateDynamicKey("status.claim.submitted", "Submitted") },
            { value: "under_review", label: translateDynamicKey("status.claim.under_review", "Under review") },
            { value: "approved", label: translateDynamicKey("status.claim.approved", "Approved") },
            { value: "rejected", label: translateDynamicKey("status.claim.rejected", "Rejected") },
            { value: "closed", label: t("staffClaims.optClosed") },
          ]}
        />
        <Select
          label={t("staffClaims.conflictLabel")}
          value={conflictFilter}
          onChange={(e) => setConflictFilter(e.target.value as ConflictFilter)}
          options={[
            { value: "all", label: t("staffClaims.optAllItems") },
            { value: "competing", label: t("staffClaims.optCompetingOnly") },
            { value: "single", label: t("staffClaims.optSingleOnly") },
          ]}
        />
      </FilterControls>

      {loading ? (
        <Skeleton variant="card" count={3} label={t("staffClaims.loadingLabel")} />
      ) : error ? (
        <ErrorState
          eyebrow={t("staffClaims.errEyebrow")}
          title={t("staffClaims.errTitle")}
          description={error}
          onRetry={() => void loadQueue()}
        />
      ) : claims.length === 0 ? (
        <EmptyState
          eyebrow={t("staffClaims.emptyEyebrow")}
          title={t("staffClaims.emptyTitle")}
          description={t("staffClaims.emptyDesc")}
          icon="shield-check"
          actions={
            <RouterLinkButton to={`/staff/${org}/inventory`} variant="secondary" size="sm">
              {t("staffClaims.inspectInventory")}
            </RouterLinkButton>
          }
        />
      ) : filteredClaims.length === 0 ? (
        <EmptyState
          eyebrow={t("staffClaims.filteredEyebrow")}
          title={t("staffClaims.filteredTitle")}
          description={t("staffClaims.filteredDesc")}
          icon="filter-off"
        />
      ) : (
        <div className={styles.stackMd}>
          <DataTable
            caption={t("staffClaims.tableCaption")}
            columns={columns}
            rows={filteredClaims}
            getRowKey={(row) => row.publicId}
            getMobileTitle={(row) => `${shortRef("CLM", row.publicId)} · ${shortRef("ITM", row.foundItem)}`}
            getMobileBadge={(row) => {
              const badge = localizedClaimStatusBadge(row.status, translateDynamicKey);
              return <StatusBadge label={badge.label} tone={badge.tone} />;
            }}
            getMobileActions={(row) => (
              <RouterLinkButton to={`/staff/${org}/claims/${row.publicId}`} variant="primary" size="sm">
                {t("staffClaims.mobileVerify")}
              </RouterLinkButton>
            )}
          />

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
    </div>
  );
}
