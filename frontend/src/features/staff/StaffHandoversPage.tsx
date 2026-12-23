import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  listAllStaffClaims,
  type StaffClaim,
} from "../../api/claimsApi";
import { OwnerApiError, type CategoryItem } from "../../api/ownerReportsApi";
import {
  cancelStaffPickup,
  listAllStaffPickups,
  listStaffPickupsPage,
  MAX_PICKUP_NOTES_CHARS,
  PICKUPS_PAGE_SIZE,
  scheduleStaffPickup,
  type PickupRecord,
  type PickupStatus,
} from "../../api/pickupsApi";
import {
  getItem,
  listAssignedLocations,
  listStaffCategories,
  type StaffItem,
  type StaffLocation,
} from "../../api/staffInventoryApi";
import { isValidUuid } from "../../auth/sessionContract";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Button,
  Card,
  Checkbox,
  ConfirmationDialog,
  DataTable,
  type DataTableColumn,
  Dialog,
  EmptyState,
  ErrorState,
  FilterControls,
  Icon,
  Input,
  Pagination,
  RadioGroup,
  SearchField,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../../components";
import { shortRef } from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import {
  localizedCategoryTitle,
  localizedPickupStatusBadge,
  useI18n,
  type TranslationKey,
} from "../../i18n";
import { ItemStatusBadge, locationName, useOrg } from "./staffShared";
import styles from "../claims/claims.module.css";

type PickupFilter = "all" | PickupStatus;

function defaultLocalSlotValue(): string {
  const target = new Date(Date.now() + 60 * 60 * 1000);
  target.setMinutes(0, 0, 0);
  const y = target.getFullYear();
  const m = String(target.getMonth() + 1).padStart(2, "0");
  const d = String(target.getDate()).padStart(2, "0");
  const hh = String(target.getHours()).padStart(2, "0");
  const mm = String(target.getMinutes()).padStart(2, "0");
  return `${y}-${m}-${d}T${hh}:${mm}`;
}

function parseSlotIso(
  mode: "now" | "slot",
  slotValue: string,
  t: (key: TranslationKey) => string,
): { iso: string | null; error: string | null } {
  if (mode === "now") {
    return { iso: null, error: null };
  }
  if (!slotValue.trim()) {
    return { iso: null, error: t("staffHandover.slotRequired") };
  }
  const parsed = new Date(slotValue);
  if (Number.isNaN(parsed.getTime())) {
    return { iso: null, error: t("staffHandover.slotInvalid") };
  }
  if (parsed.getTime() < Date.now() - 30_000) {
    return { iso: null, error: t("staffHandover.slotPast") };
  }
  return { iso: parsed.toISOString(), error: null };
}

export function StaffHandoversPage() {
  const { locale, t, translateDynamicKey, biText, formatDateTime } = useI18n();
  const org = useOrg();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { session, refresh } = useAuth();

  const [pickups, setPickups] = useState<PickupRecord[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(PICKUPS_PAGE_SIZE);

  const [allPickups, setAllPickups] = useState<PickupRecord[]>([]);
  const [allClaims, setAllClaims] = useState<StaffClaim[]>([]);
  const [pickupsTruncated, setPickupsTruncated] = useState(false);
  const [claimsTruncated, setClaimsTruncated] = useState(false);
  const [itemsById, setItemsById] = useState<Record<string, StaffItem>>({});
  const [locations, setLocations] = useState<StaffLocation[]>([]);
  const [categories, setCategories] = useState<CategoryItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<PickupFilter>("all");
  const [queryText, setQueryText] = useState("");

  // Schedule state
  const [selectedClaimId, setSelectedClaimId] = useState("");
  const [timingMode, setTimingMode] = useState<"now" | "slot">("slot");
  const [slotInput, setSlotInput] = useState(defaultLocalSlotValue);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleConfirmOpen, setScheduleConfirmOpen] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const [bannerSuccess, setBannerSuccess] = useState<{ text: string; createdPickupId?: string } | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);

  // Cancel / Reschedule state
  const [cancelTarget, setCancelTarget] = useState<PickupRecord | null>(null);
  const [clearApproval, setClearApproval] = useState(false);
  const [cancelNotes, setCancelNotes] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);

  const [rescheduleTarget, setRescheduleTarget] = useState<PickupRecord | null>(null);
  const [rescheduleCancelledOk, setRescheduleCancelledOk] = useState(false);
  const [rescheduleMode, setRescheduleMode] = useState<"now" | "slot">("slot");
  const [rescheduleSlot, setRescheduleSlot] = useState(defaultLocalSlotValue);
  const [rescheduling, setRescheduling] = useState(false);
  const [rescheduleError, setRescheduleError] = useState<string | null>(null);

  const tRef = useRef(t);
  tRef.current = t;
  const abortRef = useRef<AbortController | null>(null);

  const loadHandovers = useCallback(async (silent = false) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    if (!silent) {
      setLoading(true);
      setError(null);
    }

    try {
      const offset = (page - 1) * pageSize;
      const [pageData, allPickupsRes, allClaimsRes, locsData, catsData] = await Promise.all([
        listStaffPickupsPage(org, offset, pageSize, controller.signal),
        listAllStaffPickups(org, controller.signal).catch(() => ({
          items: [] as PickupRecord[],
          totalCount: 0,
          truncated: false,
        })),
        listAllStaffClaims(org, controller.signal).catch(() => ({
          items: [] as StaffClaim[],
          totalCount: 0,
          truncated: false,
        })),
        listAssignedLocations(org, controller.signal).catch(() => [] as StaffLocation[]),
        listStaffCategories(controller.signal).catch(() => [] as CategoryItem[]),
      ]);
      if (controller.signal.aborted) return;

      setPickups(pageData.results);
      setTotalCount(pageData.count);
      setAllPickups(allPickupsRes.items.length > 0 ? allPickupsRes.items : pageData.results);
      setPickupsTruncated(allPickupsRes.truncated);
      setAllClaims(allClaimsRes.items);
      setClaimsTruncated(allClaimsRes.truncated);
      setLocations(locsData);
      setCategories(catsData);

      const claimSource = allClaimsRes.items;
      const claimIdsFromPage = new Set(pageData.results.map((p) => p.claim));
      const approvedClaims = claimSource.filter((c) => c.status === "approved");
      const uniqueItemIds = [
        ...new Set([
          ...approvedClaims.map((c) => c.foundItem),
          ...claimSource.filter((c) => claimIdsFromPage.has(c.publicId)).map((c) => c.foundItem),
        ]),
      ];

      if (uniqueItemIds.length === 0) {
        setItemsById({});
        return;
      }

      const settled = await Promise.allSettled(
        uniqueItemIds.map((itemId) => getItem(org, itemId, controller.signal)),
      );
      if (controller.signal.aborted) return;
      const nextItems: Record<string, StaffItem> = {};
      settled.forEach((res, idx) => {
        if (res.status === "fulfilled") {
          nextItems[uniqueItemIds[idx]] = res.value;
        }
      });
      setItemsById(nextItems);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setError(err.message);
      } else {
        setError(tRef.current("staffHandover.loadErr"));
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [org, page, pageSize, refresh]);

  useEffect(() => {
    if (session.status !== "authenticated") {
      setPickups([]);
      setAllPickups([]);
      setAllClaims([]);
      setItemsById({});
      setTotalCount(0);
      return;
    }
    void loadHandovers(false);
    return () => abortRef.current?.abort();
  }, [loadHandovers, session.status]);

  const claimsById = useMemo(() => {
    const map: Record<string, StaffClaim> = {};
    for (const c of allClaims) map[c.publicId] = c;
    return map;
  }, [allClaims]);

  const awaitingClaims = useMemo(() => {
    const activeScheduledClaims = new Set(
      allPickups.filter((p) => p.status === "scheduled").map((p) => p.claim),
    );
    const activeScheduledItems = new Set(
      allPickups
        .filter((p) => p.status === "scheduled")
        .map((p) => claimsById[p.claim]?.foundItem)
        .filter((id): id is string => Boolean(id)),
    );
    return allClaims.filter(
      (c) =>
        c.status === "approved" &&
        !activeScheduledClaims.has(c.publicId) &&
        !activeScheduledItems.has(c.foundItem),
    );
  }, [allClaims, allPickups, claimsById]);

  useEffect(() => {
    const requestedClaim = searchParams.get("claim");
    if (requestedClaim && isValidUuid(requestedClaim) && awaitingClaims.some((c) => c.publicId === requestedClaim)) {
      setSelectedClaimId(requestedClaim);
      return;
    }
    if (selectedClaimId && awaitingClaims.some((c) => c.publicId === selectedClaimId)) {
      return;
    }
    setSelectedClaimId(awaitingClaims[0]?.publicId ?? "");
  }, [awaitingClaims, searchParams, selectedClaimId]);

  const selectedClaim = useMemo(
    () => awaitingClaims.find((c) => c.publicId === selectedClaimId) ?? null,
    [awaitingClaims, selectedClaimId],
  );
  const selectedItem = selectedClaim ? itemsById[selectedClaim.foundItem] : undefined;

  function openScheduleConfirm(e: React.FormEvent) {
    e.preventDefault();
    setScheduleError(null);
    setBannerError(null);
    setBannerSuccess(null);
    if (!selectedClaim) {
      setScheduleError(t("staffHandover.selectClaimErr"));
      return;
    }
    if (selectedItem && selectedItem.status !== "reserved") {
      setScheduleError(t("staffHandover.itemNotReservedErr"));
      return;
    }
    const { error: slotErr } = parseSlotIso(timingMode, slotInput, t);
    if (slotErr) {
      setScheduleError(slotErr);
      return;
    }
    setScheduleConfirmOpen(true);
  }

  async function handleConfirmSchedule() {
    if (!selectedClaim || scheduling) return;
    const { iso, error: slotErr } = parseSlotIso(timingMode, slotInput, t);
    if (slotErr) {
      setScheduleConfirmOpen(false);
      setScheduleError(slotErr);
      return;
    }
    setScheduling(true);
    setScheduleError(null);

    try {
      const created = await scheduleStaffPickup(org, selectedClaim.publicId, iso);
      if (searchParams.has("claim")) {
        const nextParams = new URLSearchParams(searchParams);
        nextParams.delete("claim");
        setSearchParams(nextParams, { replace: true });
      }
      await loadHandovers(true);
      setScheduleConfirmOpen(false);
      setBannerSuccess({
        text: t("staffHandover.scheduledSuccess", {
          pkp: shortRef("PKP", created.publicId),
          clm: shortRef("CLM", created.claim),
          time: formatDateTime(created.scheduledFor),
        }),
        createdPickupId: created.publicId,
      });
    } catch (err) {
      setScheduleConfirmOpen(false);
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        if (err.status === 0) {
          await loadHandovers(true);
          setScheduleError(t("staffHandover.networkScheduleErr"));
        } else {
          setScheduleError(err.message);
        }
      } else {
        setScheduleError(t("staffHandover.scheduleGenericErr"));
      }
      await loadHandovers(true);
    } finally {
      setScheduling(false);
    }
  }

  async function handleConfirmCancel() {
    if (!cancelTarget || cancelling) return;
    if ([...cancelNotes.trim()].length > MAX_PICKUP_NOTES_CHARS) {
      setCancelError(t("staffHandover.notesLenErr", { max: MAX_PICKUP_NOTES_CHARS }));
      return;
    }
    setCancelling(true);
    setCancelError(null);
    setBannerError(null);
    setBannerSuccess(null);

    try {
      await cancelStaffPickup(org, cancelTarget.publicId, {
        clearApproval,
        notes: cancelNotes,
      });
      const cancelledRef = shortRef("PKP", cancelTarget.publicId);
      await loadHandovers(true);
      setCancelTarget(null);
      setClearApproval(false);
      setCancelNotes("");
      setBannerSuccess({
        text: clearApproval
          ? t("staffHandover.cancelClearedSuccess", { pkp: cancelledRef })
          : t("staffHandover.cancelPreservedSuccess", { pkp: cancelledRef }),
      });
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setCancelError(err.message);
      } else {
        setCancelError(t("staffHandover.cancelErr"));
      }
      await loadHandovers(true);
    } finally {
      setCancelling(false);
    }
  }

  async function handleConfirmReschedule() {
    if (!rescheduleTarget || rescheduling) return;
    const { iso, error: slotErr } = parseSlotIso(rescheduleMode, rescheduleSlot, t);
    if (slotErr) {
      setRescheduleError(slotErr);
      return;
    }
    setRescheduling(true);
    setRescheduleError(null);
    setBannerError(null);
    setBannerSuccess(null);

    try {
      if (!rescheduleCancelledOk) {
        await cancelStaffPickup(org, rescheduleTarget.publicId, {
          clearApproval: false,
          notes: "Cancelled prior slot during staff rescheduling",
        });
        setRescheduleCancelledOk(true);
      }
      const created = await scheduleStaffPickup(org, rescheduleTarget.claim, iso);
      await loadHandovers(true);
      setRescheduleTarget(null);
      setRescheduleCancelledOk(false);
      setBannerSuccess({
        text: t("staffHandover.rescheduleSuccess", {
          pkp: shortRef("PKP", created.publicId),
          time: formatDateTime(created.scheduledFor),
        }),
        createdPickupId: created.publicId,
      });
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setRescheduleError(err.message);
      } else {
        setRescheduleError(t("staffHandover.rescheduleErr"));
      }
      await loadHandovers(true);
    } finally {
      setRescheduling(false);
    }
  }

  const filteredPickups = useMemo(() => {
    const q = queryText.trim().toLowerCase();
    return pickups.filter((pickup) => {
      if (statusFilter !== "all" && pickup.status !== statusFilter) return false;
      if (!q) return true;
      const claim = claimsById[pickup.claim];
      const item = claim ? itemsById[claim.foundItem] : undefined;
      const matchedCat = item ? categories.find((c) => c.publicId === item.category) : undefined;
      const cat = matchedCat ? `${matchedCat.nameEn} ${matchedCat.nameMl ?? ""}` : "";
      const loc = locationName(locations, pickup.location, t);
      const haystack = [
        shortRef("PKP", pickup.publicId),
        shortRef("CLM", pickup.claim),
        claim ? shortRef("ITM", claim.foundItem) : "",
        pickup.publicId,
        pickup.claim,
        item?.descriptionEn ?? "",
        item?.descriptionMl ?? "",
        cat,
        loc,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [categories, claimsById, itemsById, locations, pickups, queryText, statusFilter, t]);

  const activeFilters = (statusFilter !== "all" ? 1 : 0) + (queryText.trim() ? 1 : 0);

  const columns: DataTableColumn<PickupRecord>[] = [
    {
      key: "pickup",
      header: t("staffHandover.colPickupClaim"),
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <Link to={`/staff/${org}/handovers/${row.publicId}/release`} className={styles.inlineLink}>
            <span className="type-mono-sm">{shortRef("PKP", row.publicId)}</span>
          </Link>
          <Link to={`/staff/${org}/claims/${row.claim}`} className={styles.inlineLink}>
            <span className="type-mono-sm">{shortRef("CLM", row.claim)}</span>
          </Link>
        </div>
      ),
    },
    {
      key: "item",
      header: t("staffHandover.colItemDesk"),
      renderCell: (row) => {
        const claim = claimsById[row.claim];
        const item = claim ? itemsById[claim.foundItem] : undefined;
        const matchedCat = item ? categories.find((c) => c.publicId === item.category) : undefined;
        const cat = matchedCat
          ? localizedCategoryTitle(matchedCat, locale)
          : t("staffClaims.assignedItemFallback");
        const itemDesc = item ? biText(item.descriptionEn, item.descriptionMl) : "";
        return (
          <div className={styles.stackSm}>
            <div className={styles.eyebrowRow}>
              {claim && (
                <Link to={`/staff/${org}/inventory/${claim.foundItem}`} className={styles.inlineLink}>
                  <span className="type-mono-sm">{shortRef("ITM", claim.foundItem)}</span>
                </Link>
              )}
              {item && <ItemStatusBadge status={item.status} />}
            </div>
            <span className={["type-body-sm", styles.wrapText].join(" ")}>
              {cat}
              {itemDesc ? ` — ${itemDesc}` : ""}
            </span>
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {locationName(locations, row.location, t)}
            </span>
          </div>
        );
      },
    },
    {
      key: "schedule",
      header: t("staffHandover.colSchedule"),
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <span className="type-body-sm">{formatDateTime(row.scheduledFor)}</span>
          {row.completedAt && (
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("staffHandover.releasedAt", { time: formatDateTime(row.completedAt) })}
            </span>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: t("staffHandover.colStatus"),
      renderCell: (row) => {
        const badge = localizedPickupStatusBadge(row.status, translateDynamicKey);
        return <StatusBadge label={badge.label} tone={badge.tone} />;
      },
    },
    {
      key: "actions",
      header: t("staffHandover.colActions"),
      align: "right",
      hideInMobileFields: true,
      renderCell: (row) => (
        <div className={styles.actionGroup} style={{ justifyContent: "flex-end" }}>
          {row.status === "scheduled" ? (
            <>
              <RouterLinkButton
                to={`/staff/${org}/handovers/${row.publicId}/release`}
                variant="primary"
                size="sm"
              >
                {t("staffHandover.verifyRelease")}
              </RouterLinkButton>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setRescheduleTarget(row);
                  setRescheduleCancelledOk(false);
                  setRescheduleMode("slot");
                  setRescheduleSlot(defaultLocalSlotValue());
                  setRescheduleError(null);
                }}
              >
                {t("staffHandover.reschedule")}
              </Button>
              <Button
                variant="quiet"
                size="sm"
                onClick={() => {
                  setCancelTarget(row);
                  setClearApproval(false);
                  setCancelNotes("");
                  setCancelError(null);
                }}
              >
                {t("action.cancel")}
              </Button>
            </>
          ) : (
            <RouterLinkButton
              to={`/staff/${org}/handovers/${row.publicId}/release`}
              variant="secondary"
              size="sm"
            >
              {t("staffHandover.inspect")}
            </RouterLinkButton>
          )}
        </div>
      ),
    },
  ];

  const { iso: previewIso } = parseSlotIso(timingMode, slotInput, t);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("staffClaims.breadDash"), onClick: () => navigate(`/staff/${org}`) },
            { label: t("staffHandover.title") },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              {t("staffHandover.eyebrow")}
            </span>
            <h1 className="type-headline-lg">{t("staffHandover.title")}</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("staffHandover.subtitle")}
            </p>
          </div>
          <div className={styles.headerActions}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="refresh" size={16} />}
              onClick={() => void loadHandovers(false)}
              disabled={loading}
            >
              {t("staffClaims.refreshQueue")}
            </Button>
            <RouterLinkButton to={`/staff/${org}/claims`} variant="quiet" size="sm">
              {t("staffHandover.claimsQueueLink")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {(totalCount > pickups.length || pickupsTruncated || claimsTruncated) && (
        <section aria-label={t("staffHandover.scopeAria")}>
          <h2 className="sr-only">{t("staffClaims.scopeTitle")}</h2>
          <Alert tone="info" title={t("staffHandover.scopeTitle")}>
            <span>
              {t("staffHandover.scopeBody", { loaded: pickups.length, page, total: totalCount })}
              {pickupsTruncated || claimsTruncated ? t("staffHandover.scopeTruncated") : ""}
            </span>
          </Alert>
        </section>
      )}

      {(bannerSuccess || bannerError) && (
        <section aria-label={t("staffHandover.actionStatusAria")}>
          <h2 className="sr-only">{t("staffHandover.actionStatusHeading")}</h2>
          {bannerSuccess && (
            <Alert
              tone="success"
              title={t("staffHandover.scheduleUpdatedTitle")}
              onDismiss={() => setBannerSuccess(null)}
              actions={
                bannerSuccess.createdPickupId ? (
                  <RouterLinkButton
                    to={`/staff/${org}/handovers/${bannerSuccess.createdPickupId}/release`}
                    variant="secondary"
                    size="sm"
                  >
                    {t("staffHandover.openReleaseVerification")}
                  </RouterLinkButton>
                ) : undefined
              }
            >
              <span>{bannerSuccess.text}</span>
            </Alert>
          )}

          {bannerError && (
            <Alert tone="error" title={t("staffHandover.actionFailedTitle")} onDismiss={() => setBannerError(null)}>
              <span>{bannerError}</span>
            </Alert>
          )}
        </section>
      )}

      {loading ? (
        <Skeleton variant="card" count={3} label={t("staffHandover.loadingLabel")} />
      ) : error ? (
        <ErrorState
          eyebrow={t("staffHandover.errEyebrow")}
          title={t("staffHandover.errTitle")}
          description={error}
          onRetry={() => void loadHandovers(false)}
        />
      ) : (
        <div className={styles.stackLg}>
          {/* Top Split: Approved Unscheduled Claims + Schedule Form */}
          <div className={[styles.twoColSplit, styles.twoColBalanced].join(" ")}>
            <section className={styles.archivalPanel} aria-labelledby="awaiting-scheduling-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="awaiting-scheduling-heading" className="type-headline-md">
                  {t("staffHandover.awaitingTitle", { count: awaitingClaims.length })}
                </h2>
                <StatusBadge
                  label={t("staffHandover.scheduledOnPage", {
                    count: pickups.filter((p) => p.status === "scheduled").length,
                  })}
                  tone="info"
                />
              </div>

              {awaitingClaims.length === 0 ? (
                <EmptyState
                  eyebrow={t("staffHandover.awaitingEmptyEyebrow")}
                  title={t("staffHandover.awaitingEmptyTitle")}
                  description={t("staffHandover.awaitingEmptyDesc")}
                  icon="check-circle"
                />
              ) : (
                <div className={styles.stackSm}>
                  {awaitingClaims.map((claim) => {
                    const item = itemsById[claim.foundItem];
                    const matchedCat = item ? categories.find((c) => c.publicId === item.category) : undefined;
                    const cat = matchedCat
                      ? localizedCategoryTitle(matchedCat, locale)
                      : t("staffClaims.assignedItemFallback");
                    const itemDesc = item ? biText(item.descriptionEn, item.descriptionMl) : "";
                    const isSelected = claim.publicId === selectedClaimId;
                    return (
                      <Card
                        key={claim.publicId}
                        variant={isSelected ? "accent" : "default"}
                        padding="compact"
                        header={
                          <div className={styles.evidenceHeader}>
                            <div className={styles.eyebrowRow}>
                              <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                                {shortRef("CLM", claim.publicId)} · {shortRef("ITM", claim.foundItem)}
                              </span>
                              {item && <ItemStatusBadge status={item.status} />}
                            </div>
                            <StatusBadge label={t("staffHandover.approvedUnscheduled")} tone="warning" />
                          </div>
                        }
                        footer={
                          <div className={styles.actionGroup}>
                            <Button
                              variant={isSelected ? "primary" : "secondary"}
                              size="sm"
                              onClick={() => {
                                setSelectedClaimId(claim.publicId);
                                setScheduleError(null);
                              }}
                            >
                              {isSelected ? t("staffHandover.selectedBtn") : t("staffHandover.selectBtn")}
                            </Button>
                            <Link to={`/staff/${org}/claims/${claim.publicId}`} className={styles.inlineLink}>
                              {t("staffHandover.reviewClaimLink")}
                            </Link>
                          </div>
                        }
                      >
                        <p className={["type-title-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          {cat}
                          {itemDesc ? ` — ${itemDesc}` : ""}
                        </p>
                        <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                          {t("staffHandover.deskLabel", {
                            desk: item ? locationName(locations, item.custodyLocation, t) : t("staffHandover.assignedCustodyFallback"),
                          })}
                        </p>
                      </Card>
                    );
                  })}
                </div>
              )}
            </section>

            <section className={styles.archivalPanel} aria-labelledby="schedule-form-heading">
              <h2 id="schedule-form-heading" className="type-headline-md">
                {t("staffHandover.scheduleHeading")}
              </h2>
              {!selectedClaim ? (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("staffHandover.scheduleEmptyPrompt")}
                </p>
              ) : (
                <form onSubmit={openScheduleConfirm} className={styles.stackMd} noValidate>
                  {scheduleError && (
                    <Alert tone="error" title={t("staffHandover.scheduleFailTitle")}>
                      <span>{scheduleError}</span>
                    </Alert>
                  )}

                  <div className={styles.tintedPanel}>
                    <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                      {shortRef("CLM", selectedClaim.publicId)} · {shortRef("ITM", selectedClaim.foundItem)}
                    </span>
                    <p className="type-body-sm" style={{ margin: 0 }}>
                      <strong>{t("staffHandover.collectionDeskPrefix")}</strong>{" "}
                      {selectedItem ? locationName(locations, selectedItem.custodyLocation, t) : t("staffHandover.currentCustodyFallback")}
                    </p>
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      {t("staffHandover.deskLockedNote")}
                    </p>
                  </div>

                  <RadioGroup
                    name="pickup-timing"
                    legend={t("staffHandover.timingLegend")}
                    value={timingMode}
                    onChange={(val) => {
                      setTimingMode(val as "now" | "slot");
                      setScheduleError(null);
                    }}
                    options={[
                      {
                        value: "slot",
                        label: t("staffHandover.futureSlot"),
                        description: t("staffHandover.futureSlotDesc"),
                      },
                      {
                        value: "now",
                        label: t("staffHandover.immediateSlot"),
                        description: t("staffHandover.immediateSlotDesc"),
                      },
                    ]}
                  />

                  {timingMode === "slot" && (
                    <Input
                      label={t("staffHandover.localTimeLabel")}
                      type="datetime-local"
                      value={slotInput}
                      onChange={(e) => {
                        setSlotInput(e.target.value);
                        setScheduleError(null);
                      }}
                      hint={
                        previewIso
                          ? t("staffHandover.localTimeConfirmHint", { time: formatDateTime(previewIso) })
                          : t("staffHandover.localTimeFutureHint")
                      }
                    />
                  )}

                  <div className={styles.actionGroup}>
                    <Button
                      type="submit"
                      variant="primary"
                      disabled={scheduling || (selectedItem && selectedItem.status !== "reserved")}
                      leftIcon={<Icon name="clock" size={16} />}
                    >
                      {t("staffHandover.confirmScheduleBtn")}
                    </Button>
                  </div>
                </form>
              )}
            </section>
          </div>

          {/* Bottom Ledger: Scheduled, Completed & Cancelled Pickups */}
          <section className={styles.archivalPanel} aria-labelledby="pickup-ledger-heading">
            <h2 id="pickup-ledger-heading" className="type-headline-md">
              {t("staffHandover.ledgerHeading")}
            </h2>

            <FilterControls
              ariaLabel={t("staffHandover.filterAria")}
              activeCount={activeFilters}
              summaryText={t("staffHandover.filterSummary", {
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
                label={t("staffHandover.searchLabel")}
                placeholder={t("staffHandover.searchPlaceholder")}
                value={queryText}
                onChange={setQueryText}
              />
              <Select
                label={t("staffHandover.statusFilterLabel")}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as PickupFilter)}
                options={[
                  { value: "all", label: t("staffHandover.allStatuses") },
                  { value: "scheduled", label: translateDynamicKey("status.pickup.scheduled", "Scheduled") },
                  { value: "completed", label: translateDynamicKey("status.pickup.completed", "Completed") },
                  { value: "cancelled", label: translateDynamicKey("status.pickup.cancelled", "Cancelled") },
                ]}
              />
            </FilterControls>

            {pickups.length === 0 ? (
              <EmptyState
                eyebrow={t("staffHandover.emptyLedgerEyebrow")}
                title={t("staffHandover.emptyLedgerTitle")}
                description={t("staffHandover.emptyLedgerDesc")}
                icon="inbox"
              />
            ) : filteredPickups.length === 0 ? (
              <EmptyState
                eyebrow={t("staffHandover.filteredLedgerEyebrow")}
                title={t("staffHandover.filteredLedgerTitle")}
                description={t("staffHandover.filteredLedgerDesc")}
                icon="filter-off"
              />
            ) : (
              <>
                <DataTable
                  caption={t("staffHandover.tableCaption")}
                  columns={columns}
                  rows={filteredPickups}
                  getRowKey={(row) => row.publicId}
                  getMobileTitle={(row) => `${shortRef("PKP", row.publicId)} · ${shortRef("CLM", row.claim)}`}
                  getMobileBadge={(row) => {
                    const b = localizedPickupStatusBadge(row.status, translateDynamicKey);
                    return <StatusBadge label={b.label} tone={b.tone} />;
                  }}
                  getMobileActions={(row) => (
                    <div className={styles.actionGroup}>
                      <RouterLinkButton
                        to={`/staff/${org}/handovers/${row.publicId}/release`}
                        variant={row.status === "scheduled" ? "primary" : "secondary"}
                        size="sm"
                      >
                        {row.status === "scheduled" ? t("staffHandover.verifyRelease") : t("staffHandover.inspect")}
                      </RouterLinkButton>
                      {row.status === "scheduled" && (
                        <>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => {
                              setRescheduleTarget(row);
                              setRescheduleCancelledOk(false);
                              setRescheduleMode("slot");
                              setRescheduleSlot(defaultLocalSlotValue());
                              setRescheduleError(null);
                            }}
                          >
                            {t("staffHandover.reschedule")}
                          </Button>
                          <Button
                            variant="quiet"
                            size="sm"
                            onClick={() => {
                              setCancelTarget(row);
                              setClearApproval(false);
                              setCancelNotes("");
                              setCancelError(null);
                            }}
                          >
                            {t("action.cancel")}
                          </Button>
                        </>
                      )}
                    </div>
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
              </>
            )}
          </section>
        </div>
      )}

      {/* Confirm Schedule Dialog */}
      <ConfirmationDialog
        open={scheduleConfirmOpen}
        onClose={() => setScheduleConfirmOpen(false)}
        onConfirm={() => void handleConfirmSchedule()}
        title={t("staffHandover.confirmScheduleTitle", {
          ref: selectedClaim ? shortRef("CLM", selectedClaim.publicId) : t("staffHandover.claimFallback"),
        })}
        description={
          timingMode === "now"
            ? t("staffHandover.confirmScheduleNowDesc")
            : t("staffHandover.confirmScheduleSlotDesc", {
                time: previewIso ? formatDateTime(previewIso) : slotInput,
              })
        }
        confirmLabel={t("staffHandover.schedulePickupCta")}
        busy={scheduling}
      />

      {/* Cancel Pickup Dialog */}
      <Dialog
        open={Boolean(cancelTarget)}
        onClose={() => {
          if (!cancelling) setCancelTarget(null);
        }}
        title={t("staffHandover.cancelDialogTitle", {
          pkp: cancelTarget ? shortRef("PKP", cancelTarget.publicId) : "",
        })}
        description={t("staffHandover.cancelDialogDesc")}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelTarget(null)} disabled={cancelling}>
              {t("staffHandover.keepAppointment")}
            </Button>
            <Button
              variant="destructive"
              busy={cancelling}
              loadingText={t("staffHandover.cancelling")}
              onClick={() => void handleConfirmCancel()}
            >
              {clearApproval ? t("staffHandover.cancelAndClearBtn") : t("staffHandover.cancelOnlyBtn")}
            </Button>
          </>
        }
      >
        <div className={styles.stackMd}>
          {cancelError && (
            <Alert tone="error" title={t("staffHandover.cancelFailTitle")}>
              <span>{cancelError}</span>
            </Alert>
          )}
          <Checkbox
            label={t("staffHandover.clearApprovalLabel")}
            description={t("staffHandover.clearApprovalDesc")}
            checked={clearApproval}
            onChange={(e) => setClearApproval(e.target.checked)}
            disabled={cancelling}
          />
          <Textarea
            label={t("staffHandover.cancelReasonLabel")}
            optionalText={t("staffHandover.cancelReasonOptional")}
            value={cancelNotes}
            onChange={(e) => setCancelNotes(e.target.value)}
            rows={3}
            showCount
            softMaxLength={MAX_PICKUP_NOTES_CHARS}
            disabled={cancelling}
          />
        </div>
      </Dialog>

      {/* Reschedule Pickup Dialog (Two-step Cancel without clearing approval -> Schedule replacement) */}
      <Dialog
        open={Boolean(rescheduleTarget)}
        onClose={() => {
          if (!rescheduling) setRescheduleTarget(null);
        }}
        title={t("staffHandover.rescheduleDialogTitle", {
          pkp: rescheduleTarget ? shortRef("PKP", rescheduleTarget.publicId) : "",
        })}
        description={t("staffHandover.rescheduleDialogDesc")}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRescheduleTarget(null)} disabled={rescheduling}>
              {t("action.close")}
            </Button>
            <Button
              variant="primary"
              busy={rescheduling}
              loadingText={t("staffHandover.updatingSchedule")}
              onClick={() => void handleConfirmReschedule()}
            >
              {rescheduleCancelledOk ? t("staffHandover.scheduleReplacementBtn") : t("staffHandover.confirmRescheduleBtn")}
            </Button>
          </>
        }
      >
        <div className={styles.stackMd}>
          {rescheduleCancelledOk && (
            <Alert tone="warning" title={t("staffHandover.priorCancelledTitle")}>
              <span>
                {t("staffHandover.priorCancelledBody")}
              </span>
            </Alert>
          )}
          {rescheduleError && (
            <Alert tone="error" title={t("staffHandover.rescheduleIssueTitle")}>
              <span>{rescheduleError}</span>
            </Alert>
          )}
          <RadioGroup
            name="reschedule-timing"
            legend={t("staffHandover.replacementTimingLegend")}
            value={rescheduleMode}
            onChange={(val) => {
              setRescheduleMode(val as "now" | "slot");
              setRescheduleError(null);
            }}
            options={[
              { value: "slot", label: t("staffHandover.scheduleNewLabel") },
              { value: "now", label: t("staffHandover.immediateSlot") },
            ]}
          />
          {rescheduleMode === "slot" && (
            <Input
              label={t("staffHandover.newLocalTimeLabel")}
              type="datetime-local"
              value={rescheduleSlot}
              onChange={(e) => setRescheduleSlot(e.target.value)}
            />
          )}
        </div>
      </Dialog>
    </div>
  );
}
