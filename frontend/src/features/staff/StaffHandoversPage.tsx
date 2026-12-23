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
import {
  formatDateTime,
  pickupStatusLabel,
  shortRef,
} from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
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

function parseSlotIso(mode: "now" | "slot", slotValue: string): { iso: string | null; error: string | null } {
  if (mode === "now") {
    return { iso: null, error: null };
  }
  if (!slotValue.trim()) {
    return { iso: null, error: "Select a collection date and time, or choose immediate pickup." };
  }
  const parsed = new Date(slotValue);
  if (Number.isNaN(parsed.getTime())) {
    return { iso: null, error: "Enter a valid local date and time for collection." };
  }
  if (parsed.getTime() < Date.now() - 30_000) {
    return { iso: null, error: "Scheduled collection time must not be in the past." };
  }
  return { iso: parsed.toISOString(), error: null };
}

export function StaffHandoversPage() {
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
        setError("Unable to load assigned handover tasks right now.");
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
      setScheduleError("Select an eligible approved claim before scheduling.");
      return;
    }
    if (selectedItem && selectedItem.status !== "reserved") {
      setScheduleError("Pickup scheduling requires the associated item to remain reserved.");
      return;
    }
    const { error: slotErr } = parseSlotIso(timingMode, slotInput);
    if (slotErr) {
      setScheduleError(slotErr);
      return;
    }
    setScheduleConfirmOpen(true);
  }

  async function handleConfirmSchedule() {
    if (!selectedClaim || scheduling) return;
    const { iso, error: slotErr } = parseSlotIso(timingMode, slotInput);
    if (slotErr) {
      setScheduleConfirmOpen(false);
      setScheduleError(slotErr);
      return;
    }
    setScheduling(true);
    setScheduleError(null);

    try {
      const created = await scheduleStaffPickup(org, selectedClaim.publicId, iso);
      setScheduleConfirmOpen(false);
      if (searchParams.has("claim")) {
        const nextParams = new URLSearchParams(searchParams);
        nextParams.delete("claim");
        setSearchParams(nextParams, { replace: true });
      }
      setBannerSuccess({
        text: `Pickup ${shortRef("PKP", created.publicId)} scheduled for ${shortRef("CLM", created.claim)} (${formatDateTime(created.scheduledFor)}).`,
        createdPickupId: created.publicId,
      });
      await loadHandovers(true);
    } catch (err) {
      setScheduleConfirmOpen(false);
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        if (err.status === 0) {
          await loadHandovers(true);
          setScheduleError("Connection interrupted while scheduling. Queue refreshed below—check before retrying.");
        } else {
          setScheduleError(err.message);
        }
      } else {
        setScheduleError("Could not schedule this pickup appointment.");
      }
      await loadHandovers(true);
    } finally {
      setScheduling(false);
    }
  }

  async function handleConfirmCancel() {
    if (!cancelTarget || cancelling) return;
    if ([...cancelNotes.trim()].length > MAX_PICKUP_NOTES_CHARS) {
      setCancelError(`Keep notes within ${MAX_PICKUP_NOTES_CHARS} characters.`);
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
      setCancelTarget(null);
      setClearApproval(false);
      setCancelNotes("");
      setBannerSuccess({
        text: clearApproval
          ? `Pickup ${cancelledRef} cancelled and claim approval cleared (item returned to held custody).`
          : `Pickup ${cancelledRef} cancelled. Approved claim remains reserved so a new slot can be scheduled.`,
      });
      await loadHandovers(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setCancelError(err.message);
      } else {
        setCancelError("Unable to cancel this pickup appointment.");
      }
      await loadHandovers(true);
    } finally {
      setCancelling(false);
    }
  }

  async function handleConfirmReschedule() {
    if (!rescheduleTarget || rescheduling) return;
    const { iso, error: slotErr } = parseSlotIso(rescheduleMode, rescheduleSlot);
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
      setRescheduleTarget(null);
      setRescheduleCancelledOk(false);
      setBannerSuccess({
        text: `Appointment rescheduled cleanly as ${shortRef("PKP", created.publicId)} (${formatDateTime(created.scheduledFor)}).`,
        createdPickupId: created.publicId,
      });
      await loadHandovers(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setRescheduleError(err.message);
      } else {
        setRescheduleError("Could not finish scheduling the replacement pickup slot.");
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
      const cat = item ? categories.find((c) => c.publicId === item.category)?.nameEn ?? "" : "";
      const loc = locationName(locations, pickup.location);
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
  }, [categories, claimsById, itemsById, locations, pickups, queryText, statusFilter]);

  const activeFilters = (statusFilter !== "all" ? 1 : 0) + (queryText.trim() ? 1 : 0);

  const columns: DataTableColumn<PickupRecord>[] = [
    {
      key: "pickup",
      header: "Pickup & claim",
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
      header: "Item & desk",
      renderCell: (row) => {
        const claim = claimsById[row.claim];
        const item = claim ? itemsById[claim.foundItem] : undefined;
        const cat = item ? categories.find((c) => c.publicId === item.category)?.nameEn ?? "Assigned item" : "Assigned item";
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
              {item?.descriptionEn || item?.descriptionMl ? ` — ${item.descriptionEn || item.descriptionMl}` : ""}
            </span>
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {locationName(locations, row.location)}
            </span>
          </div>
        );
      },
    },
    {
      key: "schedule",
      header: "Scheduled / completed",
      renderCell: (row) => (
        <div className={styles.stackSm}>
          <span className="type-body-sm">{formatDateTime(row.scheduledFor)}</span>
          {row.completedAt && (
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              Released {formatDateTime(row.completedAt)}
            </span>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      renderCell: (row) => {
        const badge = pickupStatusLabel(row.status);
        return <StatusBadge label={badge.label} tone={badge.tone} />;
      },
    },
    {
      key: "actions",
      header: "Actions",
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
                Verify release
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
                Reschedule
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
                Cancel
              </Button>
            </>
          ) : (
            <RouterLinkButton
              to={`/staff/${org}/handovers/${row.publicId}/release`}
              variant="secondary"
              size="sm"
            >
              Inspect
            </RouterLinkButton>
          )}
        </div>
      ),
    },
  ];

  const { iso: previewIso } = parseSlotIso(timingMode, slotInput);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Staff dashboard", onClick: () => navigate(`/staff/${org}`) },
            { label: "Handover tasks" },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              Custody release &amp; appointments
            </span>
            <h1 className="type-headline-lg">Handover tasks</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              Schedule collection slots for approved claims, manage cancellations or rescheduling, and complete in-person recipient release verification.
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
              Refresh queue
            </Button>
            <RouterLinkButton to={`/staff/${org}/claims`} variant="quiet" size="sm">
              Claims queue
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {(totalCount > pickups.length || pickupsTruncated || claimsTruncated) && (
        <section aria-label="Handover queue scope notice">
          <h2 className="sr-only">Queue scope notice</h2>
          <Alert tone="info" title="Page-local queue notice">
            <span>
              Filters apply to the {pickups.length} pickup records loaded on page {page} ({totalCount} total assigned pickups).
              {pickupsTruncated || claimsTruncated
                ? " Awaiting-schedule calculations cover up to the first 500 assigned records."
                : ""}
            </span>
          </Alert>
        </section>
      )}

      {(bannerSuccess || bannerError) && (
        <section aria-label="Handover action status">
          <h2 className="sr-only">Handover action updates</h2>
          {bannerSuccess && (
            <Alert
              tone="success"
              title="Handover schedule updated"
              onDismiss={() => setBannerSuccess(null)}
              actions={
                bannerSuccess.createdPickupId ? (
                  <RouterLinkButton
                    to={`/staff/${org}/handovers/${bannerSuccess.createdPickupId}/release`}
                    variant="secondary"
                    size="sm"
                  >
                    Open release verification
                  </RouterLinkButton>
                ) : undefined
              }
            >
              <span>{bannerSuccess.text}</span>
            </Alert>
          )}

          {bannerError && (
            <Alert tone="error" title="Handover action failed" onDismiss={() => setBannerError(null)}>
              <span>{bannerError}</span>
            </Alert>
          )}
        </section>
      )}

      {loading ? (
        <Skeleton variant="card" count={3} label="Loading handover queue and approved claims" />
      ) : error ? (
        <ErrorState
          eyebrow="Handovers unavailable"
          title="Could not load handover tasks"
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
                  Approved claims awaiting pickup ({awaitingClaims.length})
                </h2>
                <StatusBadge
                  label={`${pickups.filter((p) => p.status === "scheduled").length} scheduled on page`}
                  tone="info"
                />
              </div>

              {awaitingClaims.length === 0 ? (
                <EmptyState
                  eyebrow="Scheduling queue"
                  title="No approved claims waiting for a pickup slot"
                  description="Approved claims without an active scheduled pickup appear here automatically."
                  icon="check-circle"
                />
              ) : (
                <div className={styles.stackSm}>
                  {awaitingClaims.map((claim) => {
                    const item = itemsById[claim.foundItem];
                    const cat = item
                      ? categories.find((c) => c.publicId === item.category)?.nameEn ?? "Assigned item"
                      : "Assigned item";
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
                            <StatusBadge label="Approved • Unscheduled" tone="warning" />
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
                              {isSelected ? "Selected for scheduling" : "Select to schedule"}
                            </Button>
                            <Link to={`/staff/${org}/claims/${claim.publicId}`} className={styles.inlineLink}>
                              Review claim
                            </Link>
                          </div>
                        }
                      >
                        <p className={["type-title-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          {cat}
                          {item?.descriptionEn || item?.descriptionMl
                            ? ` — ${item.descriptionEn || item.descriptionMl}`
                            : ""}
                        </p>
                        <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                          Desk: {item ? locationName(locations, item.custodyLocation) : "Assigned custody location"}
                        </p>
                      </Card>
                    );
                  })}
                </div>
              )}
            </section>

            <section className={styles.archivalPanel} aria-labelledby="schedule-form-heading">
              <h2 id="schedule-form-heading" className="type-headline-md">
                Schedule handover appointment
              </h2>
              {!selectedClaim ? (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Select an approved claim on the left to assign a desk pickup appointment. Claimant identities are withheld until verified in person.
                </p>
              ) : (
                <form onSubmit={openScheduleConfirm} className={styles.stackMd} noValidate>
                  {scheduleError && (
                    <Alert tone="error" title="Could not schedule pickup">
                      <span>{scheduleError}</span>
                    </Alert>
                  )}

                  <div className={styles.tintedPanel}>
                    <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                      {shortRef("CLM", selectedClaim.publicId)} · {shortRef("ITM", selectedClaim.foundItem)}
                    </span>
                    <p className="type-body-sm" style={{ margin: 0 }}>
                      <strong>Collection desk:</strong>{" "}
                      {selectedItem ? locationName(locations, selectedItem.custodyLocation) : "Current assigned custody desk"}
                    </p>
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      The pickup location is locked automatically to the item&apos;s current custody desk.
                    </p>
                  </div>

                  <RadioGroup
                    name="pickup-timing"
                    legend="Pickup timing"
                    value={timingMode}
                    onChange={(val) => {
                      setTimingMode(val as "now" | "slot");
                      setScheduleError(null);
                    }}
                    options={[
                      {
                        value: "slot",
                        label: "Schedule a local date & time",
                        description: "Converted with your browser timezone into a timezone-aware appointment.",
                      },
                      {
                        value: "now",
                        label: "Immediate desk pickup (now)",
                        description: "Creates a scheduled pickup using the current server timestamp.",
                      },
                    ]}
                  />

                  {timingMode === "slot" && (
                    <Input
                      label="Local collection date & time"
                      type="datetime-local"
                      value={slotInput}
                      onChange={(e) => {
                        setSlotInput(e.target.value);
                        setScheduleError(null);
                      }}
                      hint={previewIso ? `Confirming local time: ${formatDateTime(previewIso)}` : "Choose a future local time."}
                    />
                  )}

                  <div className={styles.actionGroup}>
                    <Button
                      type="submit"
                      variant="primary"
                      disabled={scheduling || (selectedItem && selectedItem.status !== "reserved")}
                      leftIcon={<Icon name="clock" size={16} />}
                    >
                      Confirm handover schedule
                    </Button>
                  </div>
                </form>
              )}
            </section>
          </div>

          {/* Bottom Ledger: Scheduled, Completed & Cancelled Pickups */}
          <section className={styles.archivalPanel} aria-labelledby="pickup-ledger-heading">
            <h2 id="pickup-ledger-heading" className="type-headline-md">
              Pickup &amp; handover appointments
            </h2>

            <FilterControls
              ariaLabel="Filter handover queue"
              activeCount={activeFilters}
              summaryText={`Showing ${filteredPickups.length} of ${pickups.length} loaded appointments (${totalCount} assigned total)`}
              onReset={() => {
                setStatusFilter("all");
                setQueryText("");
              }}
            >
              <SearchField
                label="Search appointments on current page"
                placeholder="Search PKP ref, CLM ref, ITM ref, desk, or item..."
                value={queryText}
                onChange={setQueryText}
              />
              <Select
                label="Pickup status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as PickupFilter)}
                options={[
                  { value: "all", label: "All pickup statuses" },
                  { value: "scheduled", label: "Scheduled" },
                  { value: "completed", label: "Completed" },
                  { value: "cancelled", label: "Cancelled" },
                ]}
              />
            </FilterControls>

            {pickups.length === 0 ? (
              <EmptyState
                eyebrow="Handover ledger"
                title="No pickup appointments recorded yet"
                description="Schedule an approved claim above to create its desk pickup appointment."
                icon="inbox"
              />
            ) : filteredPickups.length === 0 ? (
              <EmptyState
                eyebrow="Filtered appointments"
                title="No appointments on this page match your filters"
                description="Reset your filters or browse additional pages."
                icon="filter-off"
              />
            ) : (
              <>
                <DataTable
                  caption="Assigned pickup and handover appointments"
                  columns={columns}
                  rows={filteredPickups}
                  getRowKey={(row) => row.publicId}
                  getMobileTitle={(row) => `${shortRef("PKP", row.publicId)} · ${shortRef("CLM", row.claim)}`}
                  getMobileBadge={(row) => {
                    const b = pickupStatusLabel(row.status);
                    return <StatusBadge label={b.label} tone={b.tone} />;
                  }}
                  getMobileActions={(row) => (
                    <div className={styles.actionGroup}>
                      <RouterLinkButton
                        to={`/staff/${org}/handovers/${row.publicId}/release`}
                        variant={row.status === "scheduled" ? "primary" : "secondary"}
                        size="sm"
                      >
                        {row.status === "scheduled" ? "Verify release" : "Inspect"}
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
                            Reschedule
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
                            Cancel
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
        title={`Schedule pickup for ${selectedClaim ? shortRef("CLM", selectedClaim.publicId) : "claim"}?`}
        description={
          timingMode === "now"
            ? "Creates a scheduled desk pickup using the current server timestamp at the assigned custody desk."
            : `Creates a scheduled desk pickup for ${previewIso ? formatDateTime(previewIso) : slotInput}.`
        }
        confirmLabel="Schedule pickup"
        busy={scheduling}
      />

      {/* Cancel Pickup Dialog */}
      <Dialog
        open={Boolean(cancelTarget)}
        onClose={() => {
          if (!cancelling) setCancelTarget(null);
        }}
        title={`Cancel pickup ${cancelTarget ? shortRef("PKP", cancelTarget.publicId) : ""}`}
        description="Choose whether to cancel only this appointment slot or also revoke the underlying claim approval."
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelTarget(null)} disabled={cancelling}>
              Keep appointment
            </Button>
            <Button
              variant="destructive"
              busy={cancelling}
              loadingText="Cancelling..."
              onClick={() => void handleConfirmCancel()}
            >
              {clearApproval ? "Cancel pickup & clear approval" : "Cancel pickup only"}
            </Button>
          </>
        }
      >
        <div className={styles.stackMd}>
          {cancelError && (
            <Alert tone="error" title="Cancellation failed">
              <span>{cancelError}</span>
            </Alert>
          )}
          <Checkbox
            label="Also clear claim approval (revokes reservation)"
            description="When unchecked, only the appointment is cancelled; the claim stays Approved and another slot can be scheduled. When checked, the claim is cancelled and the item returns to held custody."
            checked={clearApproval}
            onChange={(e) => setClearApproval(e.target.checked)}
            disabled={cancelling}
          />
          <Textarea
            label="Cancellation reason or notes"
            optionalText="Recorded internally on revocation if clearing approval"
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
        title={`Reschedule ${rescheduleTarget ? shortRef("PKP", rescheduleTarget.publicId) : ""}`}
        description="Cancels the existing slot without clearing approval, then schedules a new appointment slot."
        footer={
          <>
            <Button variant="secondary" onClick={() => setRescheduleTarget(null)} disabled={rescheduling}>
              Close
            </Button>
            <Button
              variant="primary"
              busy={rescheduling}
              loadingText="Updating schedule..."
              onClick={() => void handleConfirmReschedule()}
            >
              {rescheduleCancelledOk ? "Schedule replacement pickup" : "Confirm reschedule"}
            </Button>
          </>
        }
      >
        <div className={styles.stackMd}>
          {rescheduleCancelledOk && (
            <Alert tone="warning" title="Prior pickup cancelled — finish scheduling new slot">
              <span>
                The old pickup slot was already cancelled cleanly (claim approval preserved). Pick a new time below to complete scheduling without re-cancelling.
              </span>
            </Alert>
          )}
          {rescheduleError && (
            <Alert tone="error" title="Rescheduling issue">
              <span>{rescheduleError}</span>
            </Alert>
          )}
          <RadioGroup
            name="reschedule-timing"
            legend="Replacement pickup timing"
            value={rescheduleMode}
            onChange={(val) => {
              setRescheduleMode(val as "now" | "slot");
              setRescheduleError(null);
            }}
            options={[
              { value: "slot", label: "Schedule new date & time" },
              { value: "now", label: "Immediate desk pickup (now)" },
            ]}
          />
          {rescheduleMode === "slot" && (
            <Input
              label="New local date & time"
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
