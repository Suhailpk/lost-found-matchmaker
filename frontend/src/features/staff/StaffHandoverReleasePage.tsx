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
import {
  claimStatusLabel,
  formatCalendarDate,
  formatDateTime,
  pickupStatusLabel,
  shortRef,
} from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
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
        setLoadError("The requested handover appointment identifier is invalid.");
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
          setLoadError(
            truncated
              ? "The pickup appointment was not found in the first 500 assigned records."
              : "This handover appointment is outside your current custody assignment or no longer exists.",
          );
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
          setLoadError("Unable to load handover release dossier right now.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [handoverId, org, refresh, validHandoverId],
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
      setReleaseError("Confirm both claimant identity verification and receipt acknowledgment.");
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
      setReleaseNotice(
        `Handover ${shortRef("PKP", result.publicId)} completed. Item marked Returned, claim Fulfilled, and competing live claims expired cleanly.`,
      );
      await loadReleaseData(true);
    } catch (err) {
      setConfirmReleaseOpen(false);
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        if (err.status === 0) {
          setReleaseError(
            "The network connection interrupted during completion. Current server state has been refreshed below—inspect before retrying.",
          );
        } else {
          setReleaseError(err.message);
        }
      } else {
        setReleaseError("Unable to complete item release right now.");
      }
      await loadReleaseData(true);
    } finally {
      setCompleting(false);
    }
  }

  async function handleConfirmCancel() {
    if (!pickup || cancelling) return;
    if ([...cancelNotes.trim()].length > MAX_PICKUP_NOTES_CHARS) {
      setCancelError(`Keep notes within ${MAX_PICKUP_NOTES_CHARS} characters.`);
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
        clearApproval
          ? "Pickup cancelled and claim approval cleared (item returned to held custody)."
          : "Pickup appointment cancelled. Claim approval remains reserved for scheduling a new slot.",
      );
      await loadReleaseData(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        setCancelError(err.message);
      } else {
        setCancelError("Unable to cancel this pickup appointment.");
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
        setRescheduleError("Choose a valid future collection date and time.");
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
        setRescheduleError("Could not schedule the new pickup appointment.");
      }
      await loadReleaseData(true);
    } finally {
      setRescheduling(false);
    }
  }

  const pkpRef = validHandoverId ? shortRef("PKP", handoverId) : "Handover";
  const pkpBadge = pickup
    ? pickupStatusLabel(pickup.status)
    : { label: "Loading", tone: "neutral" as const };
  const clmBadge = claim ? claimStatusLabel(claim.status) : null;
  const catLabel = item
    ? categories.find((c) => c.publicId === item.category)?.nameEn ?? "Assigned item"
    : "";

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Staff dashboard", onClick: () => navigate(`/staff/${org}`) },
            { label: "Handover tasks", onClick: () => navigate(`/staff/${org}/handovers`) },
            { label: pkpRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                In-person release verification
              </span>
              {pickup && <StatusBadge label={pkpBadge.label} tone={pkpBadge.tone} />}
              {clmBadge && <StatusBadge label={`Claim: ${clmBadge.label}`} tone={clmBadge.tone} />}
            </div>
            <h1 className="type-headline-lg">{pkpRef}</h1>
            {pickup && claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                Claim {shortRef("CLM", claim.publicId)} · Item {shortRef("ITM", claim.foundItem)} · Desk{" "}
                {locationName(locations, pickup.location)} · Scheduled {formatDateTime(pickup.scheduledFor)}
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
              Refresh state
            </Button>
            <RouterLinkButton to={`/staff/${org}/handovers`} variant="quiet" size="sm">
              Handover queue
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label="Loading release verification dossier" />
      ) : loadError || !pickup || !claim ? (
        <ErrorState
          eyebrow={pickupTruncated ? "Bounded lookup reached" : "Handover unavailable"}
          title="Could not load pickup release verification"
          description={loadError ?? "This pickup appointment is unavailable."}
          onRetry={validHandoverId ? () => void loadReleaseData(false) : undefined}
          actions={
            <RouterLinkButton to={`/staff/${org}/handovers`} variant="primary" size="sm">
              Return to handover tasks
            </RouterLinkButton>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          <section aria-label="Pre-release status notices" className={styles.stackSm}>
            <h2 className="sr-only">Release verification status</h2>

            {staleLocation && (
              <Alert tone="warning" title="Stale custody location — cancellation required">
                <span>
                  This item was transferred after scheduling (appointment is at{" "}
                  <strong>{locationName(locations, pickup.location)}</strong>, while current custody is{" "}
                  <strong>{locationName(locations, item?.custodyLocation ?? "")}</strong>). Cancel this pickup and schedule at the current location before releasing.
                </span>
              </Alert>
            )}

            {notReservedReady && (
              <Alert tone="warning" title="Claim or item no longer in reserved release state">
                <span>
                  Server release requires both an <strong>Approved</strong> claim and a <strong>Reserved</strong> item. Refresh or inspect the claim before attempting handover.
                </span>
              </Alert>
            )}

            {verificationState.evidenceAfterApproval && pickup.status === "scheduled" && (
              <Alert
                tone="warning"
                title="Claim evidence updated after approval"
                actions={
                  <RouterLinkButton to={`/staff/${org}/claims/${claim.publicId}`} variant="secondary" size="sm">
                    Open claim verification
                  </RouterLinkButton>
                }
              >
                <span>
                  New claimant evidence arrived after the latest approval timestamp. Cancel approval and re-verify before completing release.
                </span>
              </Alert>
            )}

            {releaseNotice && (
              <Alert tone="success" title="Handover update recorded" onDismiss={() => setReleaseNotice(null)}>
                <span>{releaseNotice}</span>
              </Alert>
            )}

            {releaseError && (
              <Alert
                tone="error"
                title="Release verification blocked"
                onDismiss={() => setReleaseError(null)}
                actions={
                  <RouterLinkButton to={`/staff/${org}/claims/${claim.publicId}`} variant="secondary" size="sm">
                    Review claim &amp; risk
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
                  Item to release
                </h2>
                {item && <ItemStatusBadge status={item.status} />}
              </div>

              {item ? (
                <>
                  <dl className={styles.metaGrid}>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">Item reference</dt>
                      <dd className="type-mono-sm">
                        <Link to={`/staff/${org}/inventory/${item.publicId}`} className={styles.inlineLink}>
                          {shortRef("ITM", item.publicId)}
                        </Link>
                      </dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">Category</dt>
                      <dd className="type-body-sm">{catLabel}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">Custody desk</dt>
                      <dd className="type-body-sm">{locationName(locations, item.custodyLocation)}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">Found / Received</dt>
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
                      Private verification notes (staff-only)
                    </span>
                    {privateDetails ? (
                      <>
                        <p className="type-body-sm" style={{ margin: 0 }}>
                          <strong>Serial / Identifier:</strong>{" "}
                          {privateDetails.serial_number || "None recorded"}
                        </p>
                        <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          <strong>Internal notes:</strong>{" "}
                          {privateDetails.verification_notes || "None recorded"}
                        </p>
                      </>
                    ) : (
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        No private detail notes recorded for this item.
                      </p>
                    )}
                  </div>

                  {itemImages.length > 0 && (
                    <div className={styles.photoStrip}>
                      {itemImages.map((img, i) => (
                        <ArchivePhoto
                          key={img.publicId}
                          src={img.original}
                          alt={`Staff archive photo ${i + 1} for ${shortRef("ITM", item.publicId)}`}
                        />
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Associated item details could not be loaded cleanly.
                </p>
              )}
            </section>

            {/* Right: Approved Claimant Evidence & Verification Summary */}
            <div className={styles.stackMd}>
              <section className={styles.archivalPanel} aria-labelledby="release-evidence-heading">
                <div className={styles.evidenceHeader}>
                  <h2 id="release-evidence-heading" className="type-headline-md">
                    Approved claim evidence ({evidence.length})
                  </h2>
                  <Link to={`/staff/${org}/claims/${claim.publicId}`} className={styles.inlineLink}>
                    Open claim dossier
                  </Link>
                </div>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Claimant identity and linked lost report details remain redacted from staff responses. Verify the recipient matches these distinguishing clues in person.
                </p>

                {evidence.length === 0 ? (
                  <EmptyState
                    eyebrow="Evidence"
                    title="No claimant evidence entries loaded"
                    description="Verify claim history on the claim dossier before release."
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
                  Verification decision state
                </h2>
                <p className="type-body-sm" style={{ margin: 0 }}>
                  <strong>Latest logged risk classification:</strong>{" "}
                  {verificationState.latestRisk ?? "Ordinary (not logged as elevated)"}
                </p>
                {verificationState.latestIndep && (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    Independent review recorded on {formatDateTime(verificationState.latestIndep.createdAt)}.
                  </p>
                )}
              </section>
            </div>
          </div>

          {/* Interactive Release Checklist or Terminal Summary */}
          <section className={styles.archivalPanel} aria-labelledby="release-actions-heading">
            <h2 id="release-actions-heading" className="type-headline-md">
              {pickup.status === "scheduled" ? "Required release confirmations" : "Handover outcome"}
            </h2>

            {pickup.status === "scheduled" ? (
              <div className={styles.stackMd}>
                <Checkbox
                  label="Confirm approved claimant identity in person"
                  description="Verified the person collecting the belonging matches this claim reference and private distinguishing evidence (no ID upload or OTP stored)."
                  checked={recipientConfirmed}
                  onChange={(e) => setRecipientConfirmed(e.target.checked)}
                  disabled={completing}
                />

                <Checkbox
                  label="Item inspected and physical receipt acknowledged"
                  description="Both staff member and recipient inspected the belonging at the desk and confirmed handover receipt."
                  checked={acknowledged}
                  onChange={(e) => setAcknowledged(e.target.checked)}
                  disabled={completing}
                />

                <RadioGroup
                  name="observed-release-risk"
                  legend="Observed risk classification at handover"
                  value={observedRisk}
                  onChange={(val) => setObservedRisk(val as VerificationRisk)}
                  options={[
                    {
                      value: "ordinary",
                      label: "Ordinary risk",
                      description: "Consistent in-person verification without new discrepancies.",
                    },
                    {
                      value: "elevated",
                      label: "Elevated risk observed",
                      description: "Requires prior elevated escalation and current independent staff verification before server permits completion.",
                    },
                  ]}
                />

                {elevatedMismatch && (
                  <Alert
                    tone="warning"
                    title="Elevated risk requires prior independent verification"
                    actions={
                      <RouterLinkButton to={`/staff/${org}/claims/${claim.publicId}`} variant="secondary" size="sm">
                        Escalate &amp; verify on claim page
                      </RouterLinkButton>
                    }
                  >
                    <span>
                      Observing elevated risk at handover will be rejected unless the claim is escalated and verified by a distinct assigned staff reviewer first.
                    </span>
                  </Alert>
                )}

                <Checkbox
                  label="Resolve claimant's linked lost report (optional)"
                  description="If the claimant linked an open LostReport to this claim, mark it Resolved atomically alongside return."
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
                    Confirm release &amp; mark returned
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
                    Reschedule appointment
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
                    Cancel pickup
                  </Button>
                </div>
              </div>
            ) : pickup.status === "completed" ? (
              <div className={styles.tintedPanel}>
                <StatusBadge label="Item returned & claim fulfilled" tone="success" icon="check-circle" />
                <p className="type-body-md" style={{ margin: 0 }}>
                  Completed at <strong>{pickup.completedAt ? formatDateTime(pickup.completedAt) : formatDateTime(pickup.scheduledFor)}</strong> at{" "}
                  <strong>{locationName(locations, pickup.location)}</strong>. Competing active claims expired atomically and the returned item is excluded from future public search.
                </p>
              </div>
            ) : (
              <div className={styles.tintedPanel}>
                <StatusBadge label="Pickup appointment cancelled" tone="neutral" />
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  This scheduled appointment was cancelled and can no longer release the item.
                </p>
                {claim.status === "approved" && item?.status === "reserved" && (
                  <div className={styles.actionGroup}>
                    <RouterLinkButton
                      to={`/staff/${org}/handovers?claim=${claim.publicId}`}
                      variant="primary"
                      size="sm"
                    >
                      Schedule replacement pickup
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
        title={`Release item and complete ${pkpRef}?`}
        description="Completing handover atomically marks the pickup Completed, the claim Fulfilled, any active competing claims Expired, and the item Returned (permanently removed from public search)."
        confirmLabel="Confirm release & mark returned"
        busy={completing}
      >
        <div className={styles.stackSm}>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>Observed risk:</strong> {observedRisk}
          </p>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>Resolve linked report:</strong> {resolveLinkedReport ? "Yes (if open linked report exists)" : "No"}
          </p>
        </div>
      </ConfirmationDialog>

      {/* Cancel Pickup Dialog */}
      <Dialog
        open={cancelOpen}
        onClose={() => {
          if (!cancelling) setCancelOpen(false);
        }}
        title={`Cancel pickup ${pkpRef}`}
        description="Choose whether to cancel only this pickup slot or clear claim approval as well."
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelOpen(false)} disabled={cancelling}>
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
            label="Also clear claim approval (returns item to held custody)"
            checked={clearApproval}
            onChange={(e) => setClearApproval(e.target.checked)}
            disabled={cancelling}
          />
          <Textarea
            label="Cancellation notes"
            optionalText="Optional"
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
        title={`Reschedule ${pkpRef}`}
        description="Cancels this pickup appointment without clearing approval, then schedules a new appointment."
        footer={
          <>
            <Button variant="secondary" onClick={() => setRescheduleOpen(false)} disabled={rescheduling}>
              Close
            </Button>
            <Button
              variant="primary"
              busy={rescheduling}
              loadingText="Rescheduling..."
              onClick={() => void handleConfirmReschedule()}
            >
              {rescheduleCancelledOk ? "Schedule replacement pickup" : "Confirm reschedule"}
            </Button>
          </>
        }
      >
        <div className={styles.stackMd}>
          {rescheduleCancelledOk && (
            <Alert tone="warning" title="Prior pickup cancelled — select replacement slot">
              <span>Pick a new time below to finish creating the new appointment cleanly.</span>
            </Alert>
          )}
          {rescheduleError && (
            <Alert tone="error" title="Rescheduling issue">
              <span>{rescheduleError}</span>
            </Alert>
          )}
          <RadioGroup
            name="release-reschedule-timing"
            legend="Replacement pickup timing"
            value={rescheduleMode}
            onChange={(val) => setRescheduleMode(val as "now" | "slot")}
            options={[
              { value: "slot", label: "Schedule new local date & time" },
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
