import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getCatalogItemDetail, type CatalogItemDetail } from "../api/catalogApi";
import {
  CLAIMS_PAGE_SIZE,
  listOwnerClaimsPage,
  type ClaimStatus,
  type OwnerClaim,
} from "../api/claimsApi";
import { OwnerApiError } from "../api/ownerReportsApi";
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
  formatDateTime,
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/claims/claims.module.css";

type ClaimFilter =
  | "all"
  | "active"
  | "submitted"
  | "under_review"
  | "approved"
  | "rejected"
  | "withdrawn"
  | "closed_other";

interface ItemLookupState {
  status: "loaded" | "withheld";
  detail?: CatalogItemDetail;
}

const FILTER_OPTIONS: ReadonlyArray<{ id: ClaimFilter; label: string }> = [
  { id: "all", label: "All claims" },
  { id: "active", label: "Active review" },
  { id: "submitted", label: "Submitted" },
  { id: "under_review", label: "Under review" },
  { id: "approved", label: "Approved" },
  { id: "rejected", label: "Rejected" },
  { id: "withdrawn", label: "Withdrawn" },
  { id: "closed_other", label: "Expired / Cancelled / Fulfilled" },
];

function matchesClaimFilter(status: ClaimStatus, filter: ClaimFilter): boolean {
  switch (filter) {
    case "all":
      return true;
    case "active":
      return status === "submitted" || status === "under_review" || status === "approved";
    case "closed_other":
      return status === "expired" || status === "cancelled" || status === "fulfilled";
    default:
      return status === filter;
  }
}

export function OwnerClaimsListPage() {
  const navigate = useNavigate();
  const { session, refresh } = useAuth();

  const [claims, setClaims] = useState<OwnerClaim[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(CLAIMS_PAGE_SIZE);
  const [itemMap, setItemMap] = useState<Record<string, ItemLookupState>>({});

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<ClaimFilter>("all");
  const [queryText, setQueryText] = useState("");

  const abortRef = useRef<AbortController | null>(null);

  const loadClaims = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const offset = (page - 1) * pageSize;
      const result = await listOwnerClaimsPage(offset, pageSize, controller.signal);
      if (controller.signal.aborted) return;

      setClaims(result.results);
      setTotalCount(result.count);

      const uniqueItems = [...new Set(result.results.map((c) => c.foundItem))];
      if (uniqueItems.length === 0) {
        setItemMap({});
        return;
      }

      const settled = await Promise.allSettled(
        uniqueItems.map((itemId) => getCatalogItemDetail(itemId, controller.signal)),
      );
      if (controller.signal.aborted) return;

      const nextMap: Record<string, ItemLookupState> = {};
      uniqueItems.forEach((itemId, idx) => {
        const entry = settled[idx];
        if (entry.status === "fulfilled") {
          nextMap[itemId] = { status: "loaded", detail: entry.value };
        } else {
          nextMap[itemId] = { status: "withheld" };
        }
      });
      setItemMap(nextMap);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setError(err.message);
      } else {
        setError("Unable to load your ownership claims right now.");
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [page, pageSize, refresh]);

  useEffect(() => {
    if (session.status !== "authenticated") {
      setClaims([]);
      setItemMap({});
      setTotalCount(0);
      return;
    }
    void loadClaims();
    return () => abortRef.current?.abort();
  }, [loadClaims, session.status]);

  const filteredClaims = useMemo(() => {
    const q = queryText.trim().toLowerCase();
    return claims.filter((claim) => {
      if (!matchesClaimFilter(claim.status, statusFilter)) return false;
      if (!q) return true;
      const clmRef = shortRef("CLM", claim.publicId).toLowerCase();
      const itmRef = shortRef("ITM", claim.foundItem).toLowerCase();
      const rptRef = claim.lostReport ? shortRef("RPT", claim.lostReport).toLowerCase() : "";
      const lookup = itemMap[claim.foundItem];
      const itemText = lookup?.detail
        ? `${lookup.detail.category.nameEn} ${lookup.detail.category.nameMl} ${lookup.detail.descriptionEn} ${lookup.detail.descriptionMl} ${lookup.detail.location.label}`.toLowerCase()
        : "";
      return (
        clmRef.includes(q) ||
        itmRef.includes(q) ||
        rptRef.includes(q) ||
        claim.publicId.toLowerCase().includes(q) ||
        itemText.includes(q)
      );
    });
  }, [claims, itemMap, queryText, statusFilter]);

  const activeFilterCount = (statusFilter !== "all" ? 1 : 0) + (queryText.trim() ? 1 : 0);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Owner workspace", onClick: () => navigate("/owner") },
            { label: "My ownership claims" },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              Private claim ledger
            </span>
            <h1 className="type-headline-lg">My ownership claims</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              Track staff verification decisions, provide additional private proof while active, or inspect outcome details for items you claimed.
            </p>
          </div>
          <div className={styles.headerActions}>
            <RouterLinkButton
              to="/search"
              variant="primary"
              size="sm"
              leftIcon={<Icon name="search" size={16} />}
            >
              Search recovered items
            </RouterLinkButton>
            <RouterLinkButton to="/owner/recovery" variant="secondary" size="sm">
              Pickups &amp; recovery
            </RouterLinkButton>
            <RouterLinkButton to="/owner/reports" variant="quiet" size="sm">
              My lost reports
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {totalCount > claims.length && (
        <section aria-label="Pagination notice">
          <h2 className="sr-only">Filter scope notice</h2>
          <Alert tone="info" title="Page-scoped filters">
            <span>
              Status and keyword filters inspect the {claims.length} claims loaded on page {page} (out of {totalCount} total claims). Use pagination below to browse additional pages.
            </span>
          </Alert>
        </section>
      )}

      <FilterControls
        ariaLabel="Filter ownership claims"
        activeCount={activeFilterCount}
        summaryText={`Showing ${filteredClaims.length} of ${claims.length} claims on this page (${totalCount} total)`}
        onReset={() => {
          setStatusFilter("all");
          setQueryText("");
        }}
      >
        <SearchField
          label="Filter loaded claims"
          placeholder="Search CLM ref, ITM ref, category, or description..."
          value={queryText}
          onChange={setQueryText}
        />
        <div className={styles.stackSm}>
          <span className="type-label-sm">Claim status</span>
          <div className={styles.chipStrip} role="group" aria-label="Filter claims by status">
            {FILTER_OPTIONS.map((opt) => (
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

      {loading ? (
        <div aria-label="Loading ownership claims">
          <Skeleton variant="card" count={3} label="Loading ownership claims" />
        </div>
      ) : error ? (
        <ErrorState
          eyebrow="Claims unavailable"
          title="Could not load your ownership claims"
          description={error}
          onRetry={() => void loadClaims()}
        />
      ) : claims.length === 0 ? (
        <EmptyState
          eyebrow="No claims submitted"
          title="You have not submitted any ownership claims yet"
          description="Search the recovered archive or inspect a match candidate to start a claim backed by your private distinguishing evidence."
          icon="shield-check"
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/search" variant="primary" size="sm">
                Find matching items
              </RouterLinkButton>
              <RouterLinkButton to="/owner/reports" variant="secondary" size="sm">
                View my lost reports
              </RouterLinkButton>
            </div>
          }
        />
      ) : filteredClaims.length === 0 ? (
        <EmptyState
          eyebrow="No matching claims on this page"
          title="No loaded claims match your active filters"
          description="Reset your filter criteria or move to another page of your claim history."
          icon="filter-off"
        />
      ) : (
        <div className={styles.stackMd}>
          {filteredClaims.map((claim) => {
            const badge = claimStatusLabel(claim.status);
            const lookup = itemMap[claim.foundItem];
            const itemTitle = lookup?.detail
              ? `${lookup.detail.category.nameEn} — ${lookup.detail.descriptionEn || lookup.detail.descriptionMl || shortRef("ITM", claim.foundItem)}`
              : `Recovered item ${shortRef("ITM", claim.foundItem)}`;

            return (
              <Card
                key={claim.publicId}
                variant="default"
                header={
                  <div className={styles.evidenceHeader}>
                    <div className={styles.eyebrowRow}>
                      <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                        {shortRef("CLM", claim.publicId)}
                      </span>
                      <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                        {shortRef("ITM", claim.foundItem)}
                      </span>
                      {claim.lostReport && (
                        <Link
                          to={`/owner/reports/${claim.lostReport}`}
                          className={styles.inlineLink}
                          style={{ fontSize: "0.8125rem" }}
                        >
                          Linked {shortRef("RPT", claim.lostReport)}
                        </Link>
                      )}
                    </div>
                    <StatusBadge label={badge.label} tone={badge.tone} />
                  </div>
                }
                footer={
                  <div className={styles.evidenceHeader} style={{ width: "100%" }}>
                    <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                      Updated {formatDateTime(claim.updatedAt)} · Submitted {formatDateTime(claim.createdAt)}
                    </span>
                    <RouterLinkButton
                      to={`/owner/claims/${claim.publicId}`}
                      variant="secondary"
                      size="sm"
                      rightIcon={<Icon name="chevron-right" size={16} />}
                    >
                      Inspect claim &amp; evidence
                    </RouterLinkButton>
                  </div>
                }
              >
                <div className={styles.stackSm}>
                  <h2 className={["type-title-md", styles.wrapText].join(" ")}>
                    {itemTitle}
                  </h2>
                  {lookup?.detail ? (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      Custody zone: {lookup.detail.location.label}
                    </p>
                  ) : (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      Public catalog summary withheld while item is reserved, unlisted, or removed from public search.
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
    </div>
  );
}
