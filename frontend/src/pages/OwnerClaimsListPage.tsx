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
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import { localizedCategoryTitle, localizedClaimStatusBadge, useI18n } from "../i18n";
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
  const { locale, t, translateDynamicKey, biText, formatDateTime } = useI18n();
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

  const tRef = useRef(t);
  tRef.current = t;
  const abortRef = useRef<AbortController | null>(null);

  const filterOptions: ReadonlyArray<{ id: ClaimFilter; label: string }> = [
    { id: "all", label: t("claimsList.filterAll") },
    { id: "active", label: t("claimsList.filterActive") },
    { id: "submitted", label: translateDynamicKey("status.claim.submitted", "Submitted") },
    { id: "under_review", label: translateDynamicKey("status.claim.under_review", "Under review") },
    { id: "approved", label: translateDynamicKey("status.claim.approved", "Approved") },
    { id: "rejected", label: translateDynamicKey("status.claim.rejected", "Rejected") },
    { id: "withdrawn", label: translateDynamicKey("status.claim.withdrawn", "Withdrawn") },
    { id: "closed_other", label: t("claimsList.filterClosedOther") },
  ];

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
        setError(tRef.current("claimsList.loadErr"));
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
            { label: t("claimNew.breadOwner"), onClick: () => navigate("/owner") },
            { label: t("claimsList.bread") },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              {t("claimsList.eyebrow")}
            </span>
            <h1 className="type-headline-lg">{t("claimsList.title")}</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("claimsList.subtitle")}
            </p>
          </div>
          <div className={styles.headerActions}>
            <RouterLinkButton
              to="/search"
              variant="primary"
              size="sm"
              leftIcon={<Icon name="search" size={16} />}
            >
              {t("claimsList.searchItems")}
            </RouterLinkButton>
            <RouterLinkButton to="/owner/recovery" variant="secondary" size="sm">
              {t("claimsList.pickupsRecovery")}
            </RouterLinkButton>
            <RouterLinkButton to="/owner/reports" variant="quiet" size="sm">
              {t("claimsList.myLostReports")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {totalCount > claims.length && (
        <section aria-label={t("claimsList.paginationNoticeAria")}>
          <h2 className="sr-only">{t("claimsList.filterScopeTitle")}</h2>
          <Alert tone="info" title={t("claimsList.pageScopedTitle")}>
            <span>
              {t("claimsList.pageScopedBody", { loaded: claims.length, page, total: totalCount })}
            </span>
          </Alert>
        </section>
      )}

      <FilterControls
        ariaLabel={t("claimsList.filterAria")}
        activeCount={activeFilterCount}
        summaryText={t("claimsList.filterSummary", {
          shown: filteredClaims.length,
          loaded: claims.length,
          total: totalCount,
        })}
        onReset={() => {
          setStatusFilter("all");
          setQueryText("");
        }}
      >
        <SearchField
          label={t("claimsList.searchLabel")}
          placeholder={t("claimsList.searchPlaceholder")}
          value={queryText}
          onChange={setQueryText}
        />
        <div className={styles.stackSm}>
          <span className="type-label-sm">{t("claimsList.statusLabel")}</span>
          <div className={styles.chipStrip} role="group" aria-label={t("claimsList.statusGroupAria")}>
            {filterOptions.map((opt) => (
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
        <div aria-label={t("claimsList.loadingLabel")}>
          <Skeleton variant="card" count={3} label={t("claimsList.loadingLabel")} />
        </div>
      ) : error ? (
        <ErrorState
          eyebrow={t("claimsList.errEyebrow")}
          title={t("claimsList.errTitle")}
          description={error}
          onRetry={() => void loadClaims()}
        />
      ) : claims.length === 0 ? (
        <EmptyState
          eyebrow={t("claimsList.emptyEyebrow")}
          title={t("claimsList.emptyTitle")}
          description={t("claimsList.emptyDesc")}
          icon="shield-check"
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/search" variant="primary" size="sm">
                {t("claimsList.findMatching")}
              </RouterLinkButton>
              <RouterLinkButton to="/owner/reports" variant="secondary" size="sm">
                {t("claimsList.viewLostReports")}
              </RouterLinkButton>
            </div>
          }
        />
      ) : filteredClaims.length === 0 ? (
        <EmptyState
          eyebrow={t("claimsList.filteredEyebrow")}
          title={t("claimsList.filteredTitle")}
          description={t("claimsList.filteredDesc")}
          icon="filter-off"
        />
      ) : (
        <div className={styles.stackMd}>
          {filteredClaims.map((claim) => {
            const badge = localizedClaimStatusBadge(claim.status, translateDynamicKey);
            const lookup = itemMap[claim.foundItem];
            const itemTitle = lookup?.detail
              ? `${localizedCategoryTitle(lookup.detail.category, locale)} — ${
                  biText(lookup.detail.descriptionEn, lookup.detail.descriptionMl) ||
                  shortRef("ITM", claim.foundItem)
                }`
              : t("claimsList.recoveredItemTitle", { ref: shortRef("ITM", claim.foundItem) });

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
                          {t("claimsList.linkedReportRef", { ref: shortRef("RPT", claim.lostReport) })}
                        </Link>
                      )}
                    </div>
                    <StatusBadge label={badge.label} tone={badge.tone} />
                  </div>
                }
                footer={
                  <div className={styles.evidenceHeader} style={{ width: "100%" }}>
                    <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                      {t("claimsList.updatedSubmitted", {
                        updated: formatDateTime(claim.updatedAt),
                        created: formatDateTime(claim.createdAt),
                      })}
                    </span>
                    <RouterLinkButton
                      to={`/owner/claims/${claim.publicId}`}
                      variant="secondary"
                      size="sm"
                      rightIcon={<Icon name="chevron-right" size={16} />}
                    >
                      {t("claimsList.inspectCta")}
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
                      {t("claimsList.custodyZone", { zone: lookup.detail.location.label })}
                    </p>
                  ) : (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      {t("claimsList.withheldNotice")}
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
