import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ACTIVE_CLAIM_STATUSES,
  getStaffClaim,
  listAllStaffClaims,
  listStaffClaimEvidence,
  listStaffVerificationLogs,
  MAX_VERIFICATION_NOTES_CHARS,
  runStaffVerificationCommand,
  staffClaimAttachmentUrl,
  type ClaimEvidenceItem,
  type StaffClaim,
  type StaffVerificationOperation,
  type VerificationLogEntry,
  type VerificationRisk,
} from "../../api/claimsApi";
import { OwnerApiError, type CategoryItem } from "../../api/ownerReportsApi";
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
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  Icon,
  RadioGroup,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../../components";
import { EvidenceAttachmentViewer } from "../claims/EvidenceAttachmentViewer";
import {
  listAllStaffPickups,
  type PickupRecord,
} from "../../api/pickupsApi";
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

interface PendingActionConfig {
  operation: StaffVerificationOperation;
  title: string;
  description: string;
  confirmLabel: string;
  tone: "default" | "destructive";
  riskLevel?: VerificationRisk;
}

export function StaffClaimDetailPage() {
  const org = useOrg();
  const { claimId = "" } = useParams();
  const navigate = useNavigate();
  const { session, refresh } = useAuth();
  const validClaimId = isValidUuid(claimId);

  const [claim, setClaim] = useState<StaffClaim | null>(null);
  const [evidence, setEvidence] = useState<ClaimEvidenceItem[]>([]);
  const [logs, setLogs] = useState<VerificationLogEntry[]>([]);
  const [siblingClaims, setSiblingClaims] = useState<StaffClaim[]>([]);
  const [siblingsTruncated, setSiblingsTruncated] = useState(false);
  const [claimPickups, setClaimPickups] = useState<PickupRecord[]>([]);

  const [item, setItem] = useState<StaffItem | null>(null);
  const [privateDetails, setPrivateDetails] = useState<PrivateDetails | null>(null);
  const [itemImages, setItemImages] = useState<StaffImage[]>([]);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<StaffLocation[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedRisk, setSelectedRisk] = useState<VerificationRisk>("ordinary");
  const [notes, setNotes] = useState("");
  const [notesError, setNotesError] = useState<string | undefined>(undefined);
  const [pendingAction, setPendingAction] = useState<PendingActionConfig | null>(null);
  const [executingCommand, setExecutingCommand] = useState(false);
  const [commandError, setCommandError] = useState<string | null>(null);
  const [commandSuccess, setCommandSuccess] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadVerificationData = useCallback(
    async (silent = false) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      if (!silent) {
        setLoading(true);
        setLoadError(null);
      }

      if (!validClaimId) {
        setClaim(null);
        setLoadError("The requested ownership claim identifier is invalid.");
        setLoading(false);
        return;
      }

      try {
        const [claimData, evidenceRows, logRows, allClaimsData, allPickupsData] = await Promise.all([
          getStaffClaim(org, claimId, controller.signal),
          listStaffClaimEvidence(org, claimId, controller.signal),
          listStaffVerificationLogs(org, claimId, controller.signal),
          listAllStaffClaims(org, controller.signal).catch(() => ({
            items: [] as StaffClaim[],
            totalCount: 0,
            truncated: false,
          })),
          listAllStaffPickups(org, controller.signal).catch(() => ({
            items: [] as PickupRecord[],
            totalCount: 0,
            truncated: false,
          })),
        ]);
        if (controller.signal.aborted) return;

        setClaim(claimData);
        setEvidence(evidenceRows);
        setLogs(logRows);
        setSiblingsTruncated(allClaimsData.truncated);
        setSiblingClaims(
          allClaimsData.items.filter((c) => c.foundItem === claimData.foundItem),
        );
        setClaimPickups(
          allPickupsData.items.filter((p) => p.claim === claimData.publicId),
        );

        const [itemRes, privRes, imgsRes, catsRes, locsRes] = await Promise.allSettled([
          getItem(org, claimData.foundItem, controller.signal),
          getPrivateDetails(org, claimData.foundItem, controller.signal),
          listImages(org, claimData.foundItem, controller.signal),
          listStaffCategories(controller.signal),
          listAssignedLocations(org, controller.signal),
        ]);
        if (controller.signal.aborted) return;

        setItem(itemRes.status === "fulfilled" ? itemRes.value : null);
        setPrivateDetails(privRes.status === "fulfilled" ? privRes.value : null);
        setItemImages(imgsRes.status === "fulfilled" ? imgsRes.value : []);
        setCategories(catsRes.status === "fulfilled" ? catsRes.value : []);
        setLocations(locsRes.status === "fulfilled" ? locsRes.value : []);
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof OwnerApiError) {
          if (err.status === 401 || err.status === 403) void refresh();
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load claim verification record right now.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [claimId, org, refresh, validClaimId],
  );

  useEffect(() => {
    if (session.status !== "authenticated") {
      setClaim(null);
      setEvidence([]);
      setLogs([]);
      setSiblingClaims([]);
      setItem(null);
      setPrivateDetails(null);
      setItemImages([]);
      return;
    }

    setNotes("");
    setNotesError(undefined);
    setCommandError(null);
    setCommandSuccess(null);
    setPendingAction(null);
    void loadVerificationData(false);

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void loadVerificationData(true);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      abortRef.current?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadVerificationData, session.status]);

  const competingOthers = useMemo(
    () => siblingClaims.filter((c) => c.publicId !== claimId),
    [claimId, siblingClaims],
  );
  const activeCompetingCount = useMemo(
    () => competingOthers.filter((c) => ACTIVE_CLAIM_STATUSES.has(c.status)).length,
    [competingOthers],
  );

  const proofState = useMemo(() => {
    const proofLogs = logs.filter((entry) => entry.decision === "independent_verified");
    const latestProof = proofLogs.length > 0 ? proofLogs[proofLogs.length - 1] : null;
    const latestRisk = logs.length > 0 ? logs[logs.length - 1].riskLevel : null;
    if (!latestProof) {
      return {
        latestProof: null,
        staleAfterRequestOrEvidence: false,
        latestRisk,
      };
    }
    const proofIdx = logs.lastIndexOf(latestProof);
    const hasLaterRequest = logs
      .slice(proofIdx + 1)
      .some((entry) => entry.decision === "evidence_requested");
    const proofEpoch = Date.parse(latestProof.createdAt);
    const hasNewerEvidence =
      !Number.isNaN(proofEpoch) &&
      evidence.some((ev) => {
        const evEpoch = Date.parse(ev.createdAt);
        return !Number.isNaN(evEpoch) && evEpoch >= proofEpoch;
      });
    return {
      latestProof,
      staleAfterRequestOrEvidence: hasLaterRequest || hasNewerEvidence,
      latestRisk,
    };
  }, [evidence, logs]);

  function openActionDialog(config: PendingActionConfig) {
    setCommandError(null);
    setCommandSuccess(null);
    if (
      config.operation !== "start" &&
      config.operation !== "escalate" &&
      [...notes.trim()].length > MAX_VERIFICATION_NOTES_CHARS
    ) {
      setNotesError(`Keep verification notes within ${MAX_VERIFICATION_NOTES_CHARS} characters.`);
      return;
    }
    setNotesError(undefined);
    setPendingAction(config);
  }

  async function handleConfirmCommand() {
    if (!claim || !pendingAction || executingCommand) return;
    setExecutingCommand(true);
    setCommandError(null);
    setCommandSuccess(null);

    try {
      await runStaffVerificationCommand(org, claim.publicId, pendingAction.operation, {
        riskLevel: pendingAction.riskLevel,
        notes,
      });
      const completedLabel = pendingAction.confirmLabel;
      setPendingAction(null);
      if (pendingAction.operation !== "start" && pendingAction.operation !== "escalate") {
        setNotes("");
      }
      setCommandSuccess(`${completedLabel} completed and saved.`);
      await loadVerificationData(true);
    } catch (err) {
      const rejectedOp = pendingAction.operation;
      setPendingAction(null);
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        if (err.status === 403 && rejectedOp === "verify-independently") {
          setCommandError(
            "Independent verification requires a different assigned staff reviewer (you cannot independently verify a claim where you are the primary reviewer).",
          );
        } else if (err.status === 403) {
          setCommandError(
            "This verification action was denied by the archive permission policy (primary-reviewer actions such as approve, reject, escalate, or revoke must be completed by the assigned primary reviewer).",
          );
        } else {
          setCommandError(err.message);
        }
      } else {
        setCommandError("Unable to complete verification command. Refresh and verify claim state.");
      }
      await loadVerificationData(true);
    } finally {
      setExecutingCommand(false);
    }
  }

  const claimRef = validClaimId ? shortRef("CLM", claimId) : "Claim";
  const claimBadge = claim
    ? claimStatusLabel(claim.status)
    : { label: "Loading", tone: "neutral" as const };
  const categoryLabel = item
    ? categories.find((c) => c.publicId === item.category)?.nameEn ?? "Assigned item"
    : "";

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Staff dashboard", onClick: () => navigate(`/staff/${org}`) },
            { label: "Claims queue", onClick: () => navigate(`/staff/${org}/claims`) },
            { label: claimRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                Staff ownership verification
              </span>
              {claim && <StatusBadge label={claimBadge.label} tone={claimBadge.tone} />}
              {proofState.latestRisk === "elevated" && (
                <StatusBadge label="Elevated risk logged" tone="warning" icon="alert-triangle" />
              )}
              {competingOthers.length > 0 && (
                <StatusBadge
                  label={`${competingOthers.length} competing claim${competingOthers.length === 1 ? "" : "s"}`}
                  tone={activeCompetingCount > 0 ? "warning" : "info"}
                  icon="alert-triangle"
                />
              )}
            </div>
            <h1 className="type-headline-lg">{claimRef}</h1>
            {claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                Claimant identity withheld by privacy boundary · Item {shortRef("ITM", claim.foundItem)} · Updated {formatDateTime(claim.updatedAt)}
              </p>
            )}
          </div>
          <div className={styles.headerActions}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="refresh" size={16} />}
              onClick={() => void loadVerificationData(false)}
              disabled={loading}
            >
              Refresh state
            </Button>
            <RouterLinkButton to={`/staff/${org}/claims`} variant="quiet" size="sm">
              Back to queue
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label="Loading claim verification dossier" />
      ) : loadError || !claim ? (
        <ErrorState
          eyebrow="Verification unavailable"
          title="Could not load claim for verification"
          description={loadError ?? "This ownership claim is outside your assigned locations or does not exist."}
          onRetry={validClaimId ? () => void loadVerificationData(false) : undefined}
          actions={
            <RouterLinkButton to={`/staff/${org}/claims`} variant="primary" size="sm">
              Return to claims queue
            </RouterLinkButton>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          {competingOthers.length > 0 && (
            <section className={styles.conflictPanel} aria-labelledby="competing-claims-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="competing-claims-heading" className="type-title-md">
                  Competing ownership claims detected ({siblingClaims.length} total on {shortRef("ITM", claim.foundItem)})
                </h2>
                <span className="type-label-sm">
                  {activeCompetingCount} other active claim{activeCompetingCount === 1 ? "" : "s"}
                </span>
              </div>
              <p className="type-body-sm" style={{ margin: 0 }}>
                Compare distinguishing evidence across all sibling claims before reserving or approving the item. Claimant identities and linked lost reports remain strictly hidden from staff.
                {siblingsTruncated ? " (Showing claims within the first 500 assigned records.)" : ""}
              </p>
              <div className={styles.stackSm}>
                {siblingClaims.map((sib) => {
                  const isCurrent = sib.publicId === claim.publicId;
                  const sibBadge = claimStatusLabel(sib.status);
                  return (
                    <div
                      key={sib.publicId}
                      className={[
                        styles.siblingCard,
                        isCurrent ? styles.siblingCardCurrent : "",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                    >
                      <div className={styles.eyebrowRow}>
                        <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                          {shortRef("CLM", sib.publicId)}
                        </span>
                        <StatusBadge label={sibBadge.label} tone={sibBadge.tone} />
                        {isCurrent && <StatusBadge label="Current" tone="sage" />}
                        <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                          Submitted {formatDateTime(sib.createdAt)}
                        </span>
                      </div>
                      {!isCurrent && (
                        <RouterLinkButton
                          to={`/staff/${org}/claims/${sib.publicId}`}
                          variant="secondary"
                          size="sm"
                        >
                          Inspect sibling claim
                        </RouterLinkButton>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          <section aria-label="Verification status and alerts" className={styles.stackSm}>
            <h2 className="sr-only">Verification alerts</h2>
            {proofState.latestProof && proofState.staleAfterRequestOrEvidence && (
              <Alert tone="warning" title="Independent verification may need refresh">
                <span>
                  Additional evidence was submitted or requested after the latest recorded independent verification ({formatDateTime(proofState.latestProof.createdAt)}). For elevated-risk claims, a distinct assigned reviewer must record fresh independent verification before approval.
                </span>
              </Alert>
            )}

            {commandError && (
              <Alert tone="error" title="Verification command rejected" onDismiss={() => setCommandError(null)}>
                <span>{commandError}</span>
              </Alert>
            )}

            {commandSuccess && (
              <Alert tone="success" title="Verification updated" onDismiss={() => setCommandSuccess(null)}>
                <span>{commandSuccess}</span>
              </Alert>
            )}
          </section>

          <div className={[styles.twoColSplit, styles.twoColBalanced].join(" ")}>
            {/* Left Panel: Authoritative Item Record & Internal Verification Notes */}
            <section className={styles.archivalPanel} aria-labelledby="item-record-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="item-record-heading" className="type-headline-md">
                  Custody item record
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
                      <dd className="type-body-sm">{categoryLabel}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">Custody desk</dt>
                      <dd className="type-body-sm">{locationName(locations, item.custodyLocation)}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">Found / Received</dt>
                      <dd className="type-body-sm">
                        {item.foundOn ? `${formatCalendarDate(item.foundOn)} · ` : ""}
                        Received {formatDateTime(item.receivedAt)}
                      </dd>
                    </div>
                  </dl>

                  {item.descriptionEn && (
                    <div className={styles.stackSm}>
                      <span className="type-label-sm">Catalog description (English)</span>
                      <p className={["type-body-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                        {item.descriptionEn}
                      </p>
                    </div>
                  )}
                  {item.descriptionMl && (
                    <div className={styles.stackSm}>
                      <span className="type-label-sm">Catalog description (Malayalam)</span>
                      <p lang="ml" className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                        {item.descriptionMl}
                      </p>
                    </div>
                  )}

                  {item.foundLocationHint && (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      <strong>Found location hint:</strong> {item.foundLocationHint}
                    </p>
                  )}

                  <div className={styles.tintedPanel}>
                    <span className="type-label-sm">
                      <Icon name="lock" size={14} style={{ verticalAlign: "text-bottom", marginRight: 4 }} />
                      Private verification markers (staff-only)
                    </span>
                    {privateDetails ? (
                      <>
                        <p className="type-body-sm" style={{ margin: 0 }}>
                          <strong>Serial / Identifier:</strong>{" "}
                          {privateDetails.serial_number ? privateDetails.serial_number : "None recorded"}
                        </p>
                        <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          <strong>Staff verification notes:</strong>{" "}
                          {privateDetails.verification_notes
                            ? privateDetails.verification_notes
                            : "No internal notes recorded"}
                        </p>
                      </>
                    ) : (
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        Internal verification notes could not be retrieved for this item.
                      </p>
                    )}
                  </div>

                  <div className={styles.stackSm}>
                    <span className="type-label-sm">Staff inventory photographs ({itemImages.length})</span>
                    {itemImages.length === 0 ? (
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        No inventory photographs uploaded for this item.
                      </p>
                    ) : (
                      <div className={styles.photoStrip}>
                        {itemImages.map((img, index) => (
                          <div key={img.publicId} className={styles.stackSm}>
                            <ArchivePhoto
                              src={img.original}
                              alt={`Staff archive photo ${index + 1} for ${shortRef("ITM", item.publicId)}`}
                            />
                            <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                              Photo #{img.position} · {img.visibility}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Found item details could not be loaded cleanly. Refresh or inspect the item from inventory.
                </p>
              )}
            </section>

            {/* Right Panel: Claimant Evidence & Verification History */}
            <div className={styles.stackMd}>
              <section className={styles.archivalPanel} aria-labelledby="claimant-evidence-heading">
                <h2 id="claimant-evidence-heading" className="type-headline-md">
                  Claimant private evidence ({evidence.length})
                </h2>

                {evidence.length === 0 ? (
                  <EmptyState
                    eyebrow="Evidence"
                    title="No private evidence entries attached"
                    description="Request additional evidence below before approving if distinguishing details are missing."
                    icon="notes"
                  />
                ) : (
                  <div className={styles.stackMd}>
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
                          {entry.statement ? (
                            <p className={["type-body-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                              {entry.statement}
                            </p>
                          ) : (
                            <p
                              className="type-body-sm"
                              style={{ color: "var(--color-on-surface-variant)", margin: 0 }}
                            >
                              Photo-only evidence submission.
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

              <section className={styles.archivalPanel} aria-labelledby="verification-log-heading">
                <h2 id="verification-log-heading" className="type-title-lg">
                  Verification decision log ({logs.length})
                </h2>
                {logs.length === 0 ? (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    No VerificationLog decisions recorded yet. Note: starting review and risk escalation are recorded on the immutable server audit log until a verification decision is logged.
                  </p>
                ) : (
                  <ul className={styles.timelineList}>
                    {logs.map((entry, idx) => {
                      const decBadge = claimStatusLabel(entry.decision);
                      return (
                        <li
                          key={`${entry.createdAt}-${idx}`}
                          className={[
                            styles.timelineEntry,
                            idx === logs.length - 1 ? styles.timelineEntryCurrent : "",
                          ]
                            .filter(Boolean)
                            .join(" ")}
                        >
                          <div className={styles.eyebrowRow}>
                            <StatusBadge label={decBadge.label} tone={decBadge.tone} />
                            <span className="type-mono-sm">Risk: {entry.riskLevel}</span>
                            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                              {formatDateTime(entry.createdAt)}
                            </span>
                          </div>
                          {entry.notes && (
                            <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                              {entry.notes}
                            </p>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>
            </div>
          </div>

          {/* Staff Verification Controls */}
          <section className={styles.archivalPanel} aria-labelledby="verification-controls-heading">
            <h2 id="verification-controls-heading" className="type-headline-md">
              Human verification actions
            </h2>

            {claim.status === "submitted" && (
              <div className={styles.stackMd}>
                <RadioGroup
                  name="verification-risk"
                  legend="Select initial verification risk classification"
                  value={selectedRisk}
                  onChange={(val) => setSelectedRisk(val as VerificationRisk)}
                  options={[
                    {
                      value: "ordinary",
                      label: "Ordinary verification risk",
                      description: "Standard belonging where single-reviewer comparison against private details is sufficient.",
                    },
                    {
                      value: "elevated",
                      label: "Elevated verification risk",
                      description: "High-value, sensitive, or disputed item requiring independent verification by a second assigned reviewer.",
                    },
                  ]}
                />
                <div className={styles.actionGroup}>
                  <Button
                    variant="primary"
                    leftIcon={<Icon name="shield-check" size={18} />}
                    onClick={() =>
                      openActionDialog({
                        operation: "start",
                        riskLevel: selectedRisk,
                        title: `Start ${selectedRisk} verification review?`,
                        description: `This moves ${claimRef} to Under review and sets you as the primary reviewer (${selectedRisk} risk).`,
                        confirmLabel: "Start verification review",
                        tone: "default",
                      })
                    }
                  >
                    Start review ({selectedRisk})
                  </Button>
                </div>
              </div>
            )}

            {(claim.status === "under_review" || claim.status === "approved") && (
              <div className={styles.stackMd}>
                <Textarea
                  label="Verification notes"
                  optionalText="Recorded in VerificationLog"
                  placeholder="Document how the claimant's details match or differ from serial numbers, markings, or photos..."
                  value={notes}
                  onChange={(e) => {
                    setNotes(e.target.value);
                    setNotesError(undefined);
                  }}
                  rows={3}
                  showCount
                  softMaxLength={MAX_VERIFICATION_NOTES_CHARS}
                  error={notesError}
                  disabled={executingCommand}
                  hint="Submitted notes are written to the immutable verification log. Claimant-facing endpoints never expose staff notes."
                />

                {claim.status === "under_review" && (
                  <div className={styles.actionGroup}>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        openActionDialog({
                          operation: "request-evidence",
                          title: `Request additional evidence for ${claimRef}?`,
                          description: "Logs an evidence request timestamp visible to the claimant so they can submit clarifying details or photos.",
                          confirmLabel: "Request additional evidence",
                          tone: "default",
                        })
                      }
                    >
                      Request additional evidence
                    </Button>

                    <Button
                      variant="secondary"
                      onClick={() =>
                        openActionDialog({
                          operation: "escalate",
                          title: `Escalate ${claimRef} to elevated risk?`,
                          description: "Upgrades verification risk to elevated. Approval will require independent verification by a second assigned staff member.",
                          confirmLabel: "Escalate to elevated risk",
                          tone: "default",
                        })
                      }
                    >
                      Escalate risk
                    </Button>

                    <Button
                      variant="secondary"
                      onClick={() =>
                        openActionDialog({
                          operation: "verify-independently",
                          title: `Record independent verification for ${claimRef}?`,
                          description: "Only an assigned colleague other than the primary reviewer can confirm an elevated-risk claim after inspecting the latest evidence.",
                          confirmLabel: "Verify independently",
                          tone: "default",
                        })
                      }
                    >
                      Verify independently
                    </Button>

                    <Button
                      variant="primary"
                      leftIcon={<Icon name="check-circle" size={18} />}
                      onClick={() =>
                        openActionDialog({
                          operation: "approve",
                          title: `Approve ${claimRef} & reserve item?`,
                          description: `Approving atomically reserves ${shortRef("ITM", claim.foundItem)} for this claimant and removes it from public search.`,
                          confirmLabel: "Approve & reserve item",
                          tone: "default",
                        })
                      }
                    >
                      Approve &amp; reserve item
                    </Button>

                    <Button
                      variant="destructive"
                      onClick={() =>
                        openActionDialog({
                          operation: "reject",
                          title: `Reject ownership claim ${claimRef}?`,
                          description: "Marks this ownership claim as Rejected. Other competing claims on the item remain unaffected.",
                          confirmLabel: "Reject claim",
                          tone: "destructive",
                        })
                      }
                    >
                      Reject claim
                    </Button>
                  </div>
                )}

                {claim.status === "approved" && (
                  <div className={styles.stackMd}>
                    {(() => {
                      const activePickup = claimPickups.find((p) => p.status === "scheduled");
                      return (
                        <Alert
                          tone="success"
                          title="Item reserved for this claimant"
                          actions={
                            activePickup ? (
                              <RouterLinkButton
                                to={`/staff/${org}/handovers/${activePickup.publicId}/release`}
                                variant="primary"
                                size="sm"
                              >
                                Verify release ({shortRef("PKP", activePickup.publicId)})
                              </RouterLinkButton>
                            ) : (
                              <RouterLinkButton
                                to={`/staff/${org}/handovers?claim=${claim.publicId}`}
                                variant="primary"
                                size="sm"
                              >
                                Schedule pickup appointment
                              </RouterLinkButton>
                            )
                          }
                        >
                          <span>
                            {activePickup
                              ? `Ownership is approved and pickup ${shortRef("PKP", activePickup.publicId)} is scheduled for ${formatDateTime(activePickup.scheduledFor)}.`
                              : "Ownership has been approved and the belonging is currently reserved. Schedule a desk collection appointment or review handover tasks."}
                          </span>
                        </Alert>
                      );
                    })()}
                    <div className={styles.actionGroup}>
                      <Button
                        variant="secondary"
                        onClick={() =>
                          openActionDialog({
                            operation: "verify-independently",
                            title: `Record independent verification on approved claim ${claimRef}?`,
                            description: "Used by a distinct assigned reviewer to record updated independent proof if required after new evidence.",
                            confirmLabel: "Verify independently",
                            tone: "default",
                          })
                        }
                      >
                        Record independent verification
                      </Button>
                      <Button
                        variant="destructive"
                        onClick={() =>
                          openActionDialog({
                            operation: "revoke",
                            title: `Revoke approval for ${claimRef}?`,
                            description: `Revoking cancels this claim's approval, cancels any pending pickup record, and returns ${shortRef("ITM", claim.foundItem)} to held custody for re-review.`,
                            confirmLabel: "Revoke approval",
                            tone: "destructive",
                          })
                        }
                      >
                        Revoke approval
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {claim.status !== "submitted" && claim.status !== "under_review" && claim.status !== "approved" && (
              <div className={styles.tintedPanel}>
                <span className="type-label-sm">Claim closed ({claimBadge.label})</span>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  This ownership claim is in a terminal state and no further verification transitions apply.
                </p>
                {claimPickups.length > 0 && (
                  <div className={styles.actionGroup}>
                    {claimPickups.map((p) => {
                      const pb = pickupStatusLabel(p.status);
                      return (
                        <RouterLinkButton
                          key={p.publicId}
                          to={`/staff/${org}/handovers/${p.publicId}/release`}
                          variant="secondary"
                          size="sm"
                        >
                          Inspect handover {shortRef("PKP", p.publicId)} ({pb.label})
                        </RouterLinkButton>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      )}

      <ConfirmationDialog
        open={Boolean(pendingAction)}
        onClose={() => setPendingAction(null)}
        onConfirm={() => void handleConfirmCommand()}
        title={pendingAction?.title ?? ""}
        description={pendingAction?.description ?? ""}
        confirmLabel={pendingAction?.confirmLabel ?? "Confirm"}
        tone={pendingAction?.tone ?? "default"}
        busy={executingCommand}
      />
    </div>
  );
}
