import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  getStaffClaim,
  listStaffClaimEvidence,
  listStaffVerificationLogs,
  staffClaimAttachmentUrl,
  type ClaimEvidenceItem,
  type StaffClaim,
  type VerificationLogEntry,
  type VerificationRisk,
} from "../../api/claimsApi";
import { OwnerApiError, type CategoryItem } from "../../api/ownerReportsApi";
import {
  cancelStaffPickup,
  completeStaffPickup,
  findStaffPickupById,
  MAX_PICKUP_NOTES_CHARS,
  scheduleStaffPickup,
  type PickupRecord,
} from "../../api/pickupsApi";
import {
  getItem,
  getPrivateDetails,
  listAssignedLocations,
  listImages,
  listStaffCategories,
  type PrivateDetails,
  type StaffImage,
  type StaffItem,
  type StaffLocation,
} from "../../api/staffInventoryApi";
import { isValidUuid } from "../../auth/sessionContract";
import { useAuth } from "../../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Button,
  Checkbox,
  ConfirmationDialog,
  Dialog,
  EmptyState,
  ErrorState,
  Icon,
  Input,
  RadioGroup,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../../components";
import { EvidenceAttachmentViewer } from "../claims/EvidenceAttachmentViewer";
import { shortRef } from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import {
  localizedCategoryTitle,
  localizedClaimStatusBadge,
  localizedPickupStatusBadge,
  useI18n,
} from "../../i18n";
import { ArchivePhoto, ItemStatusBadge, locationName, useOrg } from "./staffShared";
import styles from "../claims/claims.module.css";

function defaultSlotValue(): string {
  const target = new Date(Date.now() + 60 * 60 * 1000);
  target.setMinutes(0, 0, 0);
  const y = target.getFullYear();
  const m = String(target.getMonth() + 1).padStart(2, "0");
  const d = String(target.getDate()).padStart(2, "0");
  const hh = String(target.getHours()).padStart(2, "0");
  const mm = String(target.getMinutes()).padStart(2, "0");
  return `${y}-${m}-${d}T${hh}:${mm}`;
}

export function StaffHandoverReleasePage() {
  const { locale, t, translateDynamicKey, formatCalendarDate, formatDateTime } = useI18n();
  const org = useOrg();
  const { handoverId = "" } = useParams();
  const navigate = useNavigate();
  const { session, refresh } = useAuth();
  const validHandoverId = isValidUuid(handoverId);

  const [pickup, setPickup] = useState<PickupRecord | null>(null);
  const [pickupTruncated, setPickupTruncated] = useState(false);
  const [claim, setClaim] = useState<StaffClaim | null>(null);
  const [evidence, setEvidence] = useState<ClaimEvidenceItem[]>([]);
  const [logs, setLogs] = useState<VerificationLogEntry[]>([]);
  const [item, setItem] = useState<StaffItem | null>(null);
  const [privateDetails, setPrivateDetails] = useState<PrivateDetails | null>(null);
  const [itemImages, setItemImages] = useState<StaffImage[]>([]);
  const [locations, setLocations] = useState<StaffLocation[]>([]);
  const [categories, setCategories] = useState<CategoryItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Release verification form inputs
  const [recipientConfirmed, setRecipientConfirmed] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);
  const [observedRisk, setObservedRisk] = useState<VerificationRisk>("ordinary");
  const [resolveLinkedReport, setResolveLinkedReport] = useState(false);
  const [confirmReleaseOpen, setConfirmReleaseOpen] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [releaseError, setReleaseError] = useState<string | null>(null);
  const [releaseNotice, setReleaseNotice] = useState<string | null>(null);

  // Cancel / Reschedule state
  const [cancelOpen, setCancelOpen] = useState(false);
  const [clearApproval, setClearApproval] = useState(false);
  const [cancelNotes, setCancelNotes] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);

  const [rescheduleOpen, setRescheduleOpen] = useState(false);
  const [rescheduleCancelledOk, setRescheduleCancelledOk] = useState(false);
  const [rescheduleMode, setRescheduleMode] = useState<"now" | "slot">("slot");
  const [rescheduleSlot, setRescheduleSlot] = useState(defaultSlotValue);
  const [rescheduling, setRescheduling] = useState(false);
  const [rescheduleError, setRescheduleError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const riskLabel = useCallback(
    (risk: VerificationRisk | string) =>
      risk === "elevated" ? t("staffClaimDetail.riskWordElevated") : t("staffClaimDetail.riskWordOrdinary"),
    [t],
  );

  const loadReleaseData = useCallback(
    async (silent = false) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      if (!silent) {
        setLoading(true);
        setLoadError(null);
      }

      if (!validHandoverId) {
        setPickup(null);
        setLoadError(t("release.invalidId"));
        setLoading(false);
        return;
      }

      try {
        const [{ pickup: foundPickup, truncated }, locsData, catsData] = await Promise.all([
          findStaffPickupById(org, handoverId, controller.signal),
          listAssignedLocations(org, controller.signal).catch(() => [] as StaffLocation[]),
          listStaffCategories(controller.signal).catch(() => [] as CategoryItem[]),
        ]);
        if (controller.signal.aborted) return;

        setLocations(locsData);
        setCategories(catsData);
        setPickupTruncated(truncated);

        if (!foundPickup) {
          setPickup(null);
          setLoadError(truncated ? t("release.notFoundTruncated") : t("release.notFound"));
          setLoading(false);
          return;
        }

        setPickup(foundPickup);

        const [claimData, evRows, logRows] = await Promise.all([
          getStaffClaim(org, foundPickup.claim, controller.signal),
          listStaffClaimEvidence(org, foundPickup.claim, controller.signal).catch(
            () => [] as ClaimEvidenceItem[],
          ),
          listStaffVerificationLogs(org, foundPickup.claim, controller.signal).catch(
            () => [] as VerificationLogEntry[],
          ),
        ]);
        if (controller.signal.aborted) return;

        setClaim(claimData);
        setEvidence(evRows);
        setLogs(logRows);

        const [itemRes, privRes, imgsRes] = await Promise.allSettled([
          getItem(org, claimData.foundItem, controller.signal),
          getPrivateDetails(org, claimData.foundItem, controller.signal),
          listImages(org, claimData.foundItem, controller.signal),
        ]);
        if (controller.signal.aborted) return;

        setItem(itemRes.status === "fulfilled" ? itemRes.value : null);
        setPrivateDetails(privRes.status === "fulfilled" ? privRes.value : null);
        setItemImages(imgsRes.status === "fulfilled" ? imgsRes.value : []);
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof OwnerApiError) {
          if (err.status === 401 || err.status === 403) void refresh();
          setLoadError(err.message);
        } else {
          setLoadError(t("release.loadErr"));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [handoverId, org, refresh, t, validHandoverId],
  );

  useEffect(() => {
    if (session.status !== "authenticated") {
      setPickup(null);
      setClaim(null);
      setItem(null);
      setEvidence([]);
      setLogs([]);
      setPrivateDetails(null);
      setItemImages([]);
      return;
    }

    setRecipientConfirmed(false);
    setAcknowledged(false);
    setObservedRisk("ordinary");
    setResolveLinkedReport(false);
    setReleaseError(null);
    setReleaseNotice(null);
    void loadReleaseData(false);

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void loadReleaseData(true);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      abortRef.current?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadReleaseData, session.status]);

  const verificationState = useMemo(() => {
    const latestRisk = logs.length > 0 ? logs[logs.length - 1].riskLevel : null;
    const verifiedLogs = logs.filter((l) => l.decision === "verified");
    const latestVerified = verifiedLogs.length > 0 ? verifiedLogs[verifiedLogs.length - 1] : null;
    const indepLogs = logs.filter((l) => l.decision === "independent_verified");
    const latestIndep = indepLogs.length > 0 ? indepLogs[indepLogs.length - 1] : null;

    const latestVerifiedEpoch = latestVerified ? Date.parse(latestVerified.createdAt) : NaN;
    const evidenceAfterApproval =
      !Number.isNaN(latestVerifiedEpoch) &&
      evidence.some((ev) => {
        const ep = Date.parse(ev.createdAt);
        return !Number.isNaN(ep) && ep >= latestVerifiedEpoch;
      });

    return {
      latestRisk,
      latestVerified,
      latestIndep,
      evidenceAfterApproval,
    };
  }, [evidence, logs]);

  const staleLocation = Boolean(item && pickup && item.custodyLocation !== pickup.location);
  const notReservedReady = Boolean(
    pickup?.status === "scheduled" &&
      claim &&
      item &&
      (claim.status !== "approved" || item.status !== "reserved"),
  );
  const elevatedMismatch =
    observedRisk === "elevated" &&
    verificationState.latestRisk !== "elevated" &&
    !verificationState.latestIndep;

  async function handleConfirmRelease() {
    if (!pickup || !claim || completing) return;
    if (!recipientConfirmed || !acknowledged) {
      setConfirmReleaseOpen(false);
      setReleaseError(t("release.needChecksErr"));
      return;
    }

    setCompleting(true);
    setReleaseError(null);
    setReleaseNotice(null);

    try {
      const result = await completeStaffPickup(org, pickup.publicId, {
        recipientConfirmed: true,
        acknowledged: true,
        observedRisk,
        resolveLinkedReport,
      });
      setConfirmReleaseOpen(false);
      setReleaseNotice(t("release.completedSuccess", { pkp: shortRef("PKP", result.publicId) }));
      await loadReleaseData(true);
    } catch (err) {
      setConfirmReleaseOpen(false);
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        if (err.status === 0) {
          setReleaseError(t("release.networkCompleteErr"));
        } else {
          setReleaseError(err.message);
        }
      } else {
        setReleaseError(t("release.completeGenericErr"));
      }
      await loadReleaseData(true);
    } finally {
      setCompleting(false);
    }
  }

  async function handleConfirmCancel() {
    if (!pickup || cancelling) return;
    if ([...cancelNotes.trim()].length > MAX_PICKUP_NOTES_CHARS) {
      setCancelError(t("staffHandover.notesLenErr", { max: MAX_PICKUP_NOTES_CHARS }));
      return;
    }
    setCancelling(true);
    setCancelError(null);

    try {
      await cancelStaffPickup(org, pickup.publicId, {
        clearApproval,
        notes: cancelNotes,
      });
      setCancelOpen(false);
      setReleaseNotice(
        clearApproval ? t("release.cancelClearedNotice") : t("release.cancelPreservedNotice"),
      );
      await loadReleaseData(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setCancelError(err.message);
      } else {
        setCancelError(t("staffHandover.cancelErr"));
      }
      await loadReleaseData(true);
    } finally {
      setCancelling(false);
    }
  }

  async function handleConfirmReschedule() {
    if (!pickup || !claim || rescheduling) return;
    let scheduledIso: string | null = null;
    if (rescheduleMode === "slot") {
      const parsed = new Date(rescheduleSlot);
      if (Number.isNaN(parsed.getTime()) || parsed.getTime() < Date.now() - 30_000) {
        setRescheduleError(t("release.rescheduleInvalidFuture"));
        return;
      }
      scheduledIso = parsed.toISOString();
    }

    setRescheduling(true);
    setRescheduleError(null);

    try {
      if (!rescheduleCancelledOk) {
        await cancelStaffPickup(org, pickup.publicId, {
          clearApproval: false,
          notes: "Cancelled prior slot during release rescheduling",
        });
        setRescheduleCancelledOk(true);
      }
      const created = await scheduleStaffPickup(org, claim.publicId, scheduledIso);
      setRescheduleOpen(false);
      setRescheduleCancelledOk(false);
      navigate(`/staff/${org}/handovers/${created.publicId}/release`, { replace: true });
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setRescheduleError(err.message);
      } else {
        setRescheduleError(t("release.rescheduleNewErr"));
      }
      await loadReleaseData(true);
    } finally {
      setRescheduling(false);
    }
  }

  const pkpRef = validHandoverId ? shortRef("PKP", handoverId) : t("release.fallbackRef");
  const pkpBadge = pickup
    ? localizedPickupStatusBadge(pickup.status, translateDynamicKey)
    : { label: t("state.loading"), tone: "neutral" as const };
  const clmBadge = claim ? localizedClaimStatusBadge(claim.status, translateDynamicKey) : null;
  const matchedCat = item ? categories.find((c) => c.publicId === item.category) : undefined;
  const catLabel = item
    ? matchedCat
      ? localizedCategoryTitle(matchedCat, locale)
      : t("staffClaims.assignedItemFallback")
    : "";

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("staffClaims.breadDash"), onClick: () => navigate(`/staff/${org}`) },
            { label: t("staffHandover.title"), onClick: () => navigate(`/staff/${org}/handovers`) },
            { label: pkpRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                {t("release.eyebrow")}
              </span>
              {pickup && <StatusBadge label={pkpBadge.label} tone={pkpBadge.tone} />}
              {clmBadge && <StatusBadge label={t("recovery.claimStatusBadge", { status: clmBadge.label })} tone={clmBadge.tone} />}
            </div>
            <h1 className="type-headline-lg">{pkpRef}</h1>
            {pickup && claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                {t("release.metaLine", {
                  clm: shortRef("CLM", claim.publicId),
                  itm: shortRef("ITM", claim.foundItem),
                  desk: locationName(locations, pickup.location, t),
                  time: formatDateTime(pickup.scheduledFor),
                })}
              </p>
            )}
          </div>
          <div className={styles.headerActions}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="refresh" size={16} />}
              onClick={() => void loadReleaseData(false)}
              disabled={loading}
            >
              {t("staffClaimDetail.refreshState")}
            </Button>
            <RouterLinkButton to={`/staff/${org}/handovers`} variant="quiet" size="sm">
              {t("release.handoverQueueBtn")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label={t("release.loadingLabel")} />
      ) : loadError || !pickup || !claim ? (
        <ErrorState
          eyebrow={pickupTruncated ? t("handover.errTruncatedEyebrow") : t("staffHandover.errEyebrow")}
          title={t("release.errTitle")}
          description={loadError ?? t("release.errFallback")}
          onRetry={validHandoverId ? () => void loadReleaseData(false) : undefined}
          actions={
            <RouterLinkButton to={`/staff/${org}/handovers`} variant="primary" size="sm">
              {t("release.returnHandovers")}
            </RouterLinkButton>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          <section aria-label={t("release.actionsHeading")} className={styles.stackSm}>
            <h2 className="sr-only">{t("release.actionsHeading")}</h2>

            {staleLocation && (
              <Alert tone="warning" title={t("release.staleLocationAlert")}>
                <span>
                  {t("release.staleLocationBody", {
                    pickupDesk: locationName(locations, pickup.location, t),
                    currentDesk: locationName(locations, item?.custodyLocation ?? "", t),
                  })}
                </span>
              </Alert>
            )}

            {notReservedReady && (
              <Alert tone="warning" title={t("release.notReservedTitle")}>
                <span>
                  {t("release.notReservedBody")}
                </span>
              </Alert>
            )}

            {verificationState.evidenceAfterApproval && pickup.status === "scheduled" && (
              <Alert
                tone="warning"
                title={t("release.evidenceUpdatedTitle")}
                actions={
                  <RouterLinkButton to={`/staff/${org}/claims/${claim.publicId}`} variant="secondary" size="sm">
                    {t("release.openClaimVerification")}
                  </RouterLinkButton>
                }
              >
                <span>
                  {t("release.evidenceUpdatedBody")}
                </span>
              </Alert>
            )}

            {releaseNotice && (
              <Alert tone="success" title={t("release.updateRecordedTitle")} onDismiss={() => setReleaseNotice(null)}>
                <span>{releaseNotice}</span>
              </Alert>
            )}

            {releaseError && (
              <Alert
                tone="error"
                title={t("release.blockedTitle")}
                onDismiss={() => setReleaseError(null)}
                actions={
                  <RouterLinkButton to={`/staff/${org}/claims/${claim.publicId}`} variant="secondary" size="sm">
                    {t("release.reviewClaimRiskBtn")}
                  </RouterLinkButton>
                }
              >
                <span>{releaseError}</span>
              </Alert>
            )}
          </section>

          <div className={[styles.twoColSplit, styles.twoColBalanced].join(" ")}>
            {/* Left: Item Custody & Staff Verification Notes */}
            <section className={styles.archivalPanel} aria-labelledby="release-item-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="release-item-heading" className="type-headline-md">
                  {t("release.itemToReleaseHeading")}
                </h2>
                {item && <ItemStatusBadge status={item.status} />}
              </div>

              {item ? (
                <>
                  <dl className={styles.metaGrid}>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">{t("staffClaimDetail.dtItemRef")}</dt>
                      <dd className="type-mono-sm">
                        <Link to={`/staff/${org}/inventory/${item.publicId}`} className={styles.inlineLink}>
                          {shortRef("ITM", item.publicId)}
                        </Link>
                      </dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">{t("staffClaimDetail.dtCategory")}</dt>
                      <dd className="type-body-sm">{catLabel}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">{t("staffClaimDetail.dtCustodyDesk")}</dt>
                      <dd className="type-body-sm">{locationName(locations, item.custodyLocation, t)}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">{t("staffClaimDetail.dtFoundReceived")}</dt>
                      <dd className="type-body-sm">
                        {item.foundOn ? `${formatCalendarDate(item.foundOn)} · ` : ""}
                        {formatDateTime(item.receivedAt)}
                      </dd>
                    </div>
                  </dl>

                  {item.descriptionEn && (
                    <p className={["type-body-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                      {item.descriptionEn}
                    </p>
                  )}
                  {item.descriptionMl && (
                    <p lang="ml" className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                      {item.descriptionMl}
                    </p>
                  )}

                  <div className={styles.tintedPanel}>
                    <span className="type-label-sm">
                      <Icon name="lock" size={14} style={{ verticalAlign: "text-bottom", marginRight: 4 }} />
                      {t("staffClaimDetail.privateMarkersHeading")}
                    </span>
                    {privateDetails ? (
                      <>
                        <p className="type-body-sm" style={{ margin: 0 }}>
                          <strong>{t("staffClaimDetail.serialLabel")}</strong>{" "}
                          {privateDetails.serial_number || t("staffClaimDetail.noneRecorded")}
                        </p>
                        <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          <strong>{t("staffClaimDetail.staffNotesLabel")}</strong>{" "}
                          {privateDetails.verification_notes || t("staffClaimDetail.noneRecorded")}
                        </p>
                      </>
                    ) : (
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        {t("release.privateNotesMissing")}
                      </p>
                    )}
                  </div>

                  {itemImages.length > 0 && (
                    <div className={styles.photoStrip}>
                      {itemImages.map((img, i) => (
                        <ArchivePhoto
                          key={img.publicId}
                          src={img.original}
                          alt={t("staffClaimDetail.staffPhotoAlt", {
                            index: i + 1,
                            item: shortRef("ITM", item.publicId),
                          })}
                        />
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("release.itemLoadError")}
                </p>
              )}
            </section>

            {/* Right: Approved Claimant Evidence & Verification Summary */}
            <div className={styles.stackMd}>
              <section className={styles.archivalPanel} aria-labelledby="release-evidence-heading">
                <div className={styles.evidenceHeader}>
                  <h2 id="release-evidence-heading" className="type-headline-md">
                    {t("release.approvedEvidenceHeading", { count: evidence.length })}
                  </h2>
                  <Link to={`/staff/${org}/claims/${claim.publicId}`} className={styles.inlineLink}>
                    {t("release.openClaimDossier")}
                  </Link>
                </div>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("release.privacyGuidance")}
                </p>

                {evidence.length === 0 ? (
                  <EmptyState
                    eyebrow={t("staffClaimDetail.evidenceEyebrow")}
                    title={t("release.noEvidenceTitle")}
                    description={t("release.noEvidenceDesc")}
                    icon="notes"
                  />
                ) : (
                  <div className={styles.stackSm}>
                    {evidence.map((entry, idx) => {
                      const evRef = `EV-${idx + 1}`;
                      return (
                        <article key={entry.publicId} className={styles.evidenceCard}>
                          <div className={styles.evidenceHeader}>
                            <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                              {evRef}
                            </span>
                            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                              {formatDateTime(entry.createdAt)}
                            </span>
                          </div>
                          {entry.statement && (
                            <p className={["type-body-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                              {entry.statement}
                            </p>
                          )}
                          {entry.hasAttachment && (
                            <EvidenceAttachmentViewer
                              attachmentUrl={staffClaimAttachmentUrl(org, claim.publicId, entry.publicId)}
                              evidenceRef={evRef}
                              autoLoad
                            />
                          )}
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className={styles.archivalPanel} aria-labelledby="release-logs-heading">
                <h2 id="release-logs-heading" className="type-title-lg">
                  {t("release.decisionStateHeading")}
                </h2>
                <p className="type-body-sm" style={{ margin: 0 }}>
                  <strong>{t("release.latestRiskPrefix")}</strong>{" "}
                  {verificationState.latestRisk ? riskLabel(verificationState.latestRisk) : t("release.latestRiskDefault")}
                </p>
                {verificationState.latestIndep && (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    {t("release.indepRecordedOn", { time: formatDateTime(verificationState.latestIndep.createdAt) })}
                  </p>
                )}
              </section>
            </div>
          </div>

          {/* Interactive Release Checklist or Terminal Summary */}
          <section className={styles.archivalPanel} aria-labelledby="release-actions-heading">
            <h2 id="release-actions-heading" className="type-headline-md">
              {pickup.status === "scheduled" ? t("release.actionsHeading") : t("release.outcomeHeading")}
            </h2>

            {pickup.status === "scheduled" ? (
              <div className={styles.stackMd}>
                <Checkbox
                  label={t("release.confirmRecipient")}
                  description={t("release.confirmRecipientDesc")}
                  checked={recipientConfirmed}
                  onChange={(e) => setRecipientConfirmed(e.target.checked)}
                  disabled={completing}
                />

                <Checkbox
                  label={t("release.confirmCustody")}
                  description={t("release.confirmCustodyDesc")}
                  checked={acknowledged}
                  onChange={(e) => setAcknowledged(e.target.checked)}
                  disabled={completing}
                />

                <RadioGroup
                  name="observed-release-risk"
                  legend={t("release.observedRiskLegend")}
                  value={observedRisk}
                  onChange={(val) => setObservedRisk(val as VerificationRisk)}
                  options={[
                    {
                      value: "ordinary",
                      label: t("release.observedOrdinary"),
                      description: t("release.observedOrdinaryDesc"),
                    },
                    {
                      value: "elevated",
                      label: t("release.observedElevated"),
                      description: t("release.observedElevatedDesc"),
                    },
                  ]}
                />

                {elevatedMismatch && (
                  <Alert
                    tone="warning"
                    title={t("release.elevatedMismatchTitle")}
                    actions={
                      <RouterLinkButton to={`/staff/${org}/claims/${claim.publicId}`} variant="secondary" size="sm">
                        {t("release.escalateOnClaimBtn")}
                      </RouterLinkButton>
                    }
                  >
                    <span>
                      {t("release.elevatedMismatchBody")}
                    </span>
                  </Alert>
                )}

                <Checkbox
                  label={t("release.resolveLinkedReport")}
                  description={t("release.resolveLinkedReportDesc")}
                  checked={resolveLinkedReport}
                  onChange={(e) => setResolveLinkedReport(e.target.checked)}
                  disabled={completing}
                />

                <div className={styles.actionGroup}>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={!recipientConfirmed || !acknowledged || completing || staleLocation || notReservedReady}
                    leftIcon={<Icon name="check-circle" size={18} />}
                    onClick={() => setConfirmReleaseOpen(true)}
                  >
                    {t("release.completeCta")}
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={completing}
                    onClick={() => {
                      setRescheduleOpen(true);
                      setRescheduleCancelledOk(false);
                      setRescheduleMode("slot");
                      setRescheduleSlot(defaultSlotValue());
                      setRescheduleError(null);
                    }}
                  >
                    {t("release.rescheduleBtn")}
                  </Button>
                  <Button
                    type="button"
                    variant="destructive"
                    disabled={completing}
                    onClick={() => {
                      setCancelOpen(true);
                      setClearApproval(false);
                      setCancelNotes("");
                      setCancelError(null);
                    }}
                  >
                    {t("release.cancelPickupBtn")}
                  </Button>
                </div>
              </div>
            ) : pickup.status === "completed" ? (
              <div className={styles.tintedPanel}>
                <StatusBadge label={t("release.returnedBadge")} tone="success" icon="check-circle" />
                <p className="type-body-md" style={{ margin: 0 }}>
                  {t("release.completedBody", {
                    time: pickup.completedAt ? formatDateTime(pickup.completedAt) : formatDateTime(pickup.scheduledFor),
                    desk: locationName(locations, pickup.location, t),
                  })}
                </p>
              </div>
            ) : (
              <div className={styles.tintedPanel}>
                <StatusBadge label={t("release.cancelledBadge")} tone="neutral" />
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("release.cancelledBody")}
                </p>
                {claim.status === "approved" && item?.status === "reserved" && (
                  <div className={styles.actionGroup}>
                    <RouterLinkButton
                      to={`/staff/${org}/handovers?claim=${claim.publicId}`}
                      variant="primary"
                      size="sm"
                    >
                      {t("release.scheduleReplacementBtn")}
                    </RouterLinkButton>
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      )}

      {/* Confirm Release Dialog */}
      <ConfirmationDialog
        open={confirmReleaseOpen}
        onClose={() => setConfirmReleaseOpen(false)}
        onConfirm={() => void handleConfirmRelease()}
        title={t("release.confirmReleaseTitle", { pkp: pkpRef })}
        description={t("release.confirmReleaseDesc")}
        confirmLabel={t("release.completeCta")}
        busy={completing}
      >
        <div className={styles.stackSm}>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>{t("release.observedRiskLabel")}</strong> {riskLabel(observedRisk)}
          </p>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>{t("release.resolveLinkedSummary")}</strong>{" "}
            {resolveLinkedReport ? t("release.resolveYes") : t("common.no")}
          </p>
        </div>
      </ConfirmationDialog>

      {/* Cancel Pickup Dialog */}
      <Dialog
        open={cancelOpen}
        onClose={() => {
          if (!cancelling) setCancelOpen(false);
        }}
        title={t("staffHandover.cancelDialogTitle", { pkp: pkpRef })}
        description={t("staffHandover.cancelDialogDesc")}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelOpen(false)} disabled={cancelling}>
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
            label={t("release.clearApprovalShort")}
            checked={clearApproval}
            onChange={(e) => setClearApproval(e.target.checked)}
            disabled={cancelling}
          />
          <Textarea
            label={t("release.cancelNotesLabel")}
            optionalText={t("claimNew.optional")}
            value={cancelNotes}
            onChange={(e) => setCancelNotes(e.target.value)}
            rows={3}
            showCount
            softMaxLength={MAX_PICKUP_NOTES_CHARS}
            disabled={cancelling}
          />
        </div>
      </Dialog>

      {/* Reschedule Pickup Dialog */}
      <Dialog
        open={rescheduleOpen}
        onClose={() => {
          if (!rescheduling) setRescheduleOpen(false);
        }}
        title={t("staffHandover.rescheduleDialogTitle", { pkp: pkpRef })}
        description={t("release.rescheduleDesc")}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRescheduleOpen(false)} disabled={rescheduling}>
              {t("action.close")}
            </Button>
            <Button
              variant="primary"
              busy={rescheduling}
              loadingText={t("release.rescheduling")}
              onClick={() => void handleConfirmReschedule()}
            >
              {rescheduleCancelledOk ? t("staffHandover.scheduleReplacementBtn") : t("staffHandover.confirmRescheduleBtn")}
            </Button>
          </>
        }
      >
        <div className={styles.stackMd}>
          {rescheduleCancelledOk && (
            <Alert tone="warning" title={t("release.priorCancelledShortTitle")}>
              <span>{t("release.priorCancelledShortBody")}</span>
            </Alert>
          )}
          {rescheduleError && (
            <Alert tone="error" title={t("staffHandover.rescheduleIssueTitle")}>
              <span>{rescheduleError}</span>
            </Alert>
          )}
          <RadioGroup
            name="release-reschedule-timing"
            legend={t("staffHandover.replacementTimingLegend")}
            value={rescheduleMode}
            onChange={(val) => setRescheduleMode(val as "now" | "slot")}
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
