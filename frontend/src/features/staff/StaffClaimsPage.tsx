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
import {
  claimStatusLabel,
  formatDateTime,
  shortRef,
} from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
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
        setError("Unable to load assigned ownership claims.");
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
      const cat = item
        ? categories.find((c) => c.publicId === item.category)?.nameEn ?? ""
        : "";
      const loc = item ? locationName(locations, item.custodyLocation) : "";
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
  }, [categories, claims, conflictByItem, conflictFilter, itemsById, locations, queryText, statusFilter]);

  const activeFilters =
    (statusFilter !== "all" ? 1 : 0) +
    (conflictFilter !== "all" ? 1 : 0) +
    (queryText.trim() ? 1 : 0);

  const columns: DataTableColumn<StaffClaim>[] = [
    {
      key: "claim",
      header: "Claim reference",
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <Link to={`/staff/${org}/claims/${row.publicId}`} className={styles.inlineLink}>
            <span className="type-mono-sm">{shortRef("CLM", row.publicId)}</span>
          </Link>
          <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            Claimant identity withheld
          </span>
        </div>
      ),
    },
    {
      key: "item",
      header: "Assigned item & custody",
      renderCell: (row) => {
        const item = itemsById[row.foundItem];
        const cat = item
          ? categories.find((c) => c.publicId === item.category)?.nameEn ?? "Assigned item"
          : "Assigned item";
        const loc = item ? locationName(locations, item.custodyLocation) : "Assigned location";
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
              {item?.descriptionEn || item?.descriptionMl
                ? ` — ${item.descriptionEn || item.descriptionMl}`
                : ""}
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
      header: "Competing claims",
      renderCell: (row) => {
        const summary = conflictByItem[row.foundItem];
        if (!summary || summary.totalClaimsForItem <= 1) {
          return <StatusBadge label="Single claim" tone="neutral" />;
        }
        return (
          <div className={styles.stackSm}>
            <StatusBadge
              label={
                summary.activeClaimsForItem > 1
                  ? `${summary.activeClaimsForItem} active competing`
                  : `${summary.totalClaimsForItem} claims on item`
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
      header: "Claim status",
      renderCell: (row) => {
        const badge = claimStatusLabel(row.status);
        return <StatusBadge label={badge.label} tone={badge.tone} />;
      },
    },
    {
      key: "updated",
      header: "Submitted / Updated",
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <span className="type-body-sm">{formatDateTime(row.updatedAt)}</span>
          <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            Filed {formatDateTime(row.createdAt)}
          </span>
        </div>
      ),
    },
    {
      key: "action",
      header: "Action",
      align: "right",
      hideInMobileFields: true,
      renderCell: (row) => (
        <RouterLinkButton
          to={`/staff/${org}/claims/${row.publicId}`}
          variant="primary"
          size="sm"
          rightIcon={<Icon name="chevron-right" size={16} />}
        >
          Verify
        </RouterLinkButton>
      ),
    },
  ];

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Staff dashboard", href: `/staff/${org}` },
            { label: "Ownership claims" },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              Human verification queue
            </span>
            <h1 className="type-headline-lg">Pending ownership claims</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              Review private distinguishing evidence against assigned custody items, escalate or verify elevated-risk claims independently, and resolve competing claims without claimant bias.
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
              Refresh queue
            </Button>
            <RouterLinkButton to={`/staff/${org}/handovers`} variant="secondary" size="sm">
              Handover tasks
            </RouterLinkButton>
            <RouterLinkButton to={`/staff/${org}/inventory`} variant="quiet" size="sm">
              Inventory catalog
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {(totalCount > claims.length || conflictsTruncated) && (
        <section aria-label="Queue scope notice">
          <h2 className="sr-only">Queue scope notice</h2>
          <Alert tone="info" title="Queue scope notice">
            <span>
              Status and search filters operate on the {claims.length} claims loaded on page {page} ({totalCount} total assigned claims).
              {conflictsTruncated
                ? " Competing-claim counts reflect the first 500 assigned claim records."
                : ""}
            </span>
          </Alert>
        </section>
      )}

      <FilterControls
        ariaLabel="Filter staff claim queue"
        activeCount={activeFilters}
        summaryText={`Showing ${filteredClaims.length} of ${claims.length} queue rows (${totalCount} assigned total)`}
        onReset={() => {
          setStatusFilter("all");
          setConflictFilter("all");
          setQueryText("");
        }}
      >
        <SearchField
          label="Search queue page"
          placeholder="Search CLM ref, ITM ref, category, custody, or description..."
          value={queryText}
          onChange={setQueryText}
        />
        <Select
          label="Claim status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as QueueStatusFilter)}
          options={[
            { value: "all", label: "All statuses" },
            { value: "active", label: "Active (Submitted / Under review / Approved)" },
            { value: "submitted", label: "Submitted" },
            { value: "under_review", label: "Under review" },
            { value: "approved", label: "Approved" },
            { value: "rejected", label: "Rejected" },
            { value: "closed", label: "Withdrawn / Expired / Cancelled / Fulfilled" },
          ]}
        />
        <Select
          label="Conflict status"
          value={conflictFilter}
          onChange={(e) => setConflictFilter(e.target.value as ConflictFilter)}
          options={[
            { value: "all", label: "All items" },
            { value: "competing", label: "Competing claims only" },
            { value: "single", label: "Single-claim items" },
          ]}
        />
      </FilterControls>

      {loading ? (
        <Skeleton variant="card" count={3} label="Loading assigned claims queue" />
      ) : error ? (
        <ErrorState
          eyebrow="Queue unavailable"
          title="Could not load assigned claims"
          description={error}
          onRetry={() => void loadQueue()}
        />
      ) : claims.length === 0 ? (
        <EmptyState
          eyebrow="Verification queue"
          title="No ownership claims assigned to your locations"
          description="Claims submitted for belongings held at your assigned custody locations will appear here for human verification."
          icon="shield-check"
          actions={
            <RouterLinkButton to={`/staff/${org}/inventory`} variant="secondary" size="sm">
              Inspect assigned inventory
            </RouterLinkButton>
          }
        />
      ) : filteredClaims.length === 0 ? (
        <EmptyState
          eyebrow="Filtered queue"
          title="No claims on this page match your filters"
          description="Reset your search or status filters, or check subsequent pages."
          icon="filter-off"
        />
      ) : (
        <div className={styles.stackMd}>
          <DataTable
            caption="Assigned ownership claims queue"
            columns={columns}
            rows={filteredClaims}
            getRowKey={(row) => row.publicId}
            getMobileTitle={(row) => `${shortRef("CLM", row.publicId)} · ${shortRef("ITM", row.foundItem)}`}
            getMobileBadge={(row) => {
              const badge = claimStatusLabel(row.status);
              return <StatusBadge label={badge.label} tone={badge.tone} />;
            }}
            getMobileActions={(row) => (
              <RouterLinkButton to={`/staff/${org}/claims/${row.publicId}`} variant="primary" size="sm">
                Verify claim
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
