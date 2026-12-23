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

interface PendingActionConfig {
  operation: StaffVerificationOperation;
  title: string;
  description: string;
  confirmLabel: string;
  tone: "default" | "destructive";
  riskLevel?: VerificationRisk;
}

export function StaffClaimDetailPage() {
  const { locale, t, tp, translateDynamicKey, formatCalendarDate, formatDateTime } = useI18n();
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

  const riskLabel = useCallback(
    (risk: VerificationRisk | string) =>
      risk === "elevated" ? t("staffClaimDetail.riskWordElevated") : t("staffClaimDetail.riskWordOrdinary"),
    [t],
  );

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
        setLoadError(t("claimDetail.invalidId"));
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
          setLoadError(t("staffClaimDetail.loadErr"));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [claimId, org, refresh, t, validClaimId],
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
      setNotesError(t("staffClaimDetail.notesLenErr", { max: MAX_VERIFICATION_NOTES_CHARS }));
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
      setCommandSuccess(t("staffClaimDetail.commandDone", { label: completedLabel }));
      await loadVerificationData(true);
    } catch (err) {
      const rejectedOp = pendingAction.operation;
      setPendingAction(null);
      if (err instanceof OwnerApiError) {
        if (err.status === 401) void refresh();
        if (err.status === 403 && rejectedOp === "verify-independently") {
          setCommandError(t("staffClaimDetail.errIndepReviewer"));
        } else if (err.status === 403) {
          setCommandError(t("staffClaimDetail.errPolicy"));
        } else {
          setCommandError(err.message);
        }
      } else {
        setCommandError(t("staffClaimDetail.commandErr"));
      }
      await loadVerificationData(true);
    } finally {
      setExecutingCommand(false);
    }
  }

  const claimRef = validClaimId ? shortRef("CLM", claimId) : t("claimDetail.fallbackHeading");
  const claimBadge = claim
    ? localizedClaimStatusBadge(claim.status, translateDynamicKey)
    : { label: t("state.loading"), tone: "neutral" as const };
  const matchedCategory = item ? categories.find((c) => c.publicId === item.category) : undefined;
  const categoryLabel = item
    ? matchedCategory
      ? localizedCategoryTitle(matchedCategory, locale)
      : t("staffClaims.assignedItemFallback")
    : "";

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("staffClaims.breadDash"), onClick: () => navigate(`/staff/${org}`) },
            { label: t("staffClaimDetail.breadQueue"), onClick: () => navigate(`/staff/${org}/claims`) },
            { label: claimRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                {t("staffClaimDetail.eyebrow")}
              </span>
              {claim && <StatusBadge label={claimBadge.label} tone={claimBadge.tone} />}
              {proofState.latestRisk === "elevated" && (
                <StatusBadge label={t("staffClaimDetail.elevatedLogged")} tone="warning" icon="alert-triangle" />
              )}
              {competingOthers.length > 0 && (
                <StatusBadge
                  label={tp("staffClaimDetail.competingOne", "staffClaimDetail.competingMany", competingOthers.length)}
                  tone={activeCompetingCount > 0 ? "warning" : "info"}
                  icon="alert-triangle"
                />
              )}
            </div>
            <h1 className="type-headline-lg">{claimRef}</h1>
            {claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                {t("staffClaimDetail.metaLine", {
                  item: shortRef("ITM", claim.foundItem),
                  updated: formatDateTime(claim.updatedAt),
                })}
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
              {t("staffClaimDetail.refreshState")}
            </Button>
            <RouterLinkButton to={`/staff/${org}/claims`} variant="quiet" size="sm">
              {t("staffClaimDetail.backQueue")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label={t("staffClaimDetail.loadingLabel")} />
      ) : loadError || !claim ? (
        <ErrorState
          eyebrow={t("staffClaimDetail.errEyebrow")}
          title={t("staffClaimDetail.errTitle")}
          description={loadError ?? t("staffClaimDetail.errFallbackDesc")}
          onRetry={validClaimId ? () => void loadVerificationData(false) : undefined}
          actions={
            <RouterLinkButton to={`/staff/${org}/claims`} variant="primary" size="sm">
              {t("staffClaimDetail.returnQueue")}
            </RouterLinkButton>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          {competingOthers.length > 0 && (
            <section className={styles.conflictPanel} aria-labelledby="competing-claims-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="competing-claims-heading" className="type-title-md">
                  {t("staffClaimDetail.competingHeading", {
                    total: siblingClaims.length,
                    item: shortRef("ITM", claim.foundItem),
                  })}
                </h2>
                <span className="type-label-sm">
                  {tp("staffClaimDetail.otherActiveOne", "staffClaimDetail.otherActiveMany", activeCompetingCount)}
                </span>
              </div>
              <p className="type-body-sm" style={{ margin: 0 }}>
                {t("staffClaimDetail.competingBody")}
                {siblingsTruncated ? t("staffClaimDetail.siblingsTruncatedNote") : ""}
              </p>
              <div className={styles.stackSm}>
                {siblingClaims.map((sib) => {
                  const isCurrent = sib.publicId === claim.publicId;
                  const sibBadge = localizedClaimStatusBadge(sib.status, translateDynamicKey);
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
                        {isCurrent && <StatusBadge label={t("staffClaimDetail.currentBadge")} tone="sage" />}
                        <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                          {t("staffClaimDetail.submittedTime", { time: formatDateTime(sib.createdAt) })}
                        </span>
                      </div>
                      {!isCurrent && (
                        <RouterLinkButton
                          to={`/staff/${org}/claims/${sib.publicId}`}
                          variant="secondary"
                          size="sm"
                        >
                          {t("staffClaimDetail.inspectSibling")}
                        </RouterLinkButton>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          <section aria-label={t("staffClaimDetail.alertsAria")} className={styles.stackSm}>
            <h2 className="sr-only">{t("staffClaimDetail.alertsHeading")}</h2>
            {proofState.latestProof && proofState.staleAfterRequestOrEvidence && (
              <Alert tone="warning" title={t("staffClaimDetail.staleProofTitle")}>
                <span>
                  {t("staffClaimDetail.staleProofBody", {
                    time: formatDateTime(proofState.latestProof.createdAt),
                  })}
                </span>
              </Alert>
            )}

            {commandError && (
              <Alert tone="error" title={t("staffClaimDetail.rejectedTitle")} onDismiss={() => setCommandError(null)}>
                <span>{commandError}</span>
              </Alert>
            )}

            {commandSuccess && (
              <Alert tone="success" title={t("staffClaimDetail.updatedTitle")} onDismiss={() => setCommandSuccess(null)}>
                <span>{commandSuccess}</span>
              </Alert>
            )}
          </section>

          <div className={[styles.twoColSplit, styles.twoColBalanced].join(" ")}>
            {/* Left Panel: Authoritative Item Record & Internal Verification Notes */}
            <section className={styles.archivalPanel} aria-labelledby="item-record-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="item-record-heading" className="type-headline-md">
                  {t("staffClaimDetail.itemRecordHeading")}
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
                      <dd className="type-body-sm">{categoryLabel}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">{t("staffClaimDetail.dtCustodyDesk")}</dt>
                      <dd className="type-body-sm">{locationName(locations, item.custodyLocation, t)}</dd>
                    </div>
                    <div className={styles.metaRow}>
                      <dt className="type-label-sm">{t("staffClaimDetail.dtFoundReceived")}</dt>
                      <dd className="type-body-sm">
                        {item.foundOn ? `${formatCalendarDate(item.foundOn)} · ` : ""}
                        {t("staffClaimDetail.receivedLabel", { time: formatDateTime(item.receivedAt) })}
                      </dd>
                    </div>
                  </dl>

                  {item.descriptionEn && (
                    <div className={styles.stackSm}>
                      <span className="type-label-sm">{t("staffClaimDetail.descEnLabel")}</span>
                      <p className={["type-body-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                        {item.descriptionEn}
                      </p>
                    </div>
                  )}
                  {item.descriptionMl && (
                    <div className={styles.stackSm}>
                      <span className="type-label-sm">{t("staffClaimDetail.descMlLabel")}</span>
                      <p lang="ml" className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                        {item.descriptionMl}
                      </p>
                    </div>
                  )}

                  {item.foundLocationHint && (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      <strong>{t("staffClaimDetail.foundHintLabel")}</strong> {item.foundLocationHint}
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
                          {privateDetails.serial_number ? privateDetails.serial_number : t("staffClaimDetail.noneRecorded")}
                        </p>
                        <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          <strong>{t("staffClaimDetail.staffNotesLabel")}</strong>{" "}
                          {privateDetails.verification_notes
                            ? privateDetails.verification_notes
                            : t("staffClaimDetail.noInternalNotes")}
                        </p>
                      </>
                    ) : (
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        {t("staffClaimDetail.privateMissing")}
                      </p>
                    )}
                  </div>

                  <div className={styles.stackSm}>
                    <span className="type-label-sm">
                      {t("staffClaimDetail.staffPhotosHeading", { count: itemImages.length })}
                    </span>
                    {itemImages.length === 0 ? (
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        {t("staffClaimDetail.noStaffPhotos")}
                      </p>
                    ) : (
                      <div className={styles.photoStrip}>
                        {itemImages.map((img, index) => (
                          <div key={img.publicId} className={styles.stackSm}>
                            <ArchivePhoto
                              src={img.original}
                              alt={t("staffClaimDetail.staffPhotoAlt", {
                                index: index + 1,
                                item: shortRef("ITM", item.publicId),
                              })}
                            />
                            <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                              {t("staffClaimDetail.photoMeta", {
                                position: img.position,
                                visibility: img.visibility,
                              })}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("staffClaimDetail.itemLoadMissing")}
                </p>
              )}
            </section>

            {/* Right Panel: Claimant Evidence & Verification History */}
            <div className={styles.stackMd}>
              <section className={styles.archivalPanel} aria-labelledby="claimant-evidence-heading">
                <h2 id="claimant-evidence-heading" className="type-headline-md">
                  {t("staffClaimDetail.claimantEvidenceHeading", { count: evidence.length })}
                </h2>

                {evidence.length === 0 ? (
                  <EmptyState
                    eyebrow={t("staffClaimDetail.evidenceEyebrow")}
                    title={t("staffClaimDetail.noEvidenceTitle")}
                    description={t("staffClaimDetail.noEvidenceDesc")}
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
                              {t("staffClaimDetail.photoOnlySubmission")}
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
                  {t("staffClaimDetail.decisionLogHeading", { count: logs.length })}
                </h2>
                {logs.length === 0 ? (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    {t("staffClaimDetail.noDecisionLogs")}
                  </p>
                ) : (
                  <ul className={styles.timelineList}>
                    {logs.map((entry, idx) => {
                      const decBadge = localizedClaimStatusBadge(entry.decision, translateDynamicKey);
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
                            <span className="type-mono-sm">
                              {t("staffClaimDetail.riskBadge", { risk: riskLabel(entry.riskLevel) })}
                            </span>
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
              {t("staffClaimDetail.actionsHeading")}
            </h2>

            {claim.status === "submitted" && (
              <div className={styles.stackMd}>
                <RadioGroup
                  name="verification-risk"
                  legend={t("staffClaimDetail.riskLegend")}
                  value={selectedRisk}
                  onChange={(val) => setSelectedRisk(val as VerificationRisk)}
                  options={[
                    {
                      value: "ordinary",
                      label: t("staffClaimDetail.riskOrdinaryLabel"),
                      description: t("staffClaimDetail.riskOrdinaryDesc"),
                    },
                    {
                      value: "elevated",
                      label: t("staffClaimDetail.riskElevatedLabel"),
                      description: t("staffClaimDetail.riskElevatedDesc"),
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
                        title: t("staffClaimDetail.startDialogTitle", { risk: riskLabel(selectedRisk) }),
                        description: t("staffClaimDetail.startDialogDesc", {
                          ref: claimRef,
                          risk: riskLabel(selectedRisk),
                        }),
                        confirmLabel: t("staffClaimDetail.startConfirm"),
                        tone: "default",
                      })
                    }
                  >
                    {t("staffClaimDetail.startBtn", { risk: riskLabel(selectedRisk) })}
                  </Button>
                </div>
              </div>
            )}

            {(claim.status === "under_review" || claim.status === "approved") && (
              <div className={styles.stackMd}>
                <Textarea
                  label={t("staffClaimDetail.notesLabel")}
                  optionalText={t("staffClaimDetail.notesOptional")}
                  placeholder={t("staffClaimDetail.notesPlaceholder")}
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
                  hint={t("staffClaimDetail.notesHint")}
                />

                {claim.status === "under_review" && (
                  <div className={styles.actionGroup}>
                    <Button
                      variant="secondary"
                      onClick={() =>
                        openActionDialog({
                          operation: "request-evidence",
                          title: t("staffClaimDetail.reqEvTitle", { ref: claimRef }),
                          description: t("staffClaimDetail.reqEvDesc"),
                          confirmLabel: t("staffClaimDetail.reqEvCta"),
                          tone: "default",
                        })
                      }
                    >
                      {t("staffClaimDetail.reqEvCta")}
                    </Button>

                    <Button
                      variant="secondary"
                      onClick={() =>
                        openActionDialog({
                          operation: "escalate",
                          title: t("staffClaimDetail.escalateTitle", { ref: claimRef }),
                          description: t("staffClaimDetail.escalateDesc"),
                          confirmLabel: t("staffClaimDetail.escalateConfirm"),
                          tone: "default",
                        })
                      }
                    >
                      {t("staffClaimDetail.escalateBtn")}
                    </Button>

                    <Button
                      variant="secondary"
                      onClick={() =>
                        openActionDialog({
                          operation: "verify-independently",
                          title: t("staffClaimDetail.indepTitle", { ref: claimRef }),
                          description: t("staffClaimDetail.indepDesc"),
                          confirmLabel: t("staffClaimDetail.indepCta"),
                          tone: "default",
                        })
                      }
                    >
                      {t("staffClaimDetail.indepCta")}
                    </Button>

                    <Button
                      variant="primary"
                      leftIcon={<Icon name="check-circle" size={18} />}
                      onClick={() =>
                        openActionDialog({
                          operation: "approve",
                          title: t("staffClaimDetail.approveTitle", { ref: claimRef }),
                          description: t("staffClaimDetail.approveDesc", {
                            item: shortRef("ITM", claim.foundItem),
                          }),
                          confirmLabel: t("staffClaimDetail.approveCta"),
                          tone: "default",
                        })
                      }
                    >
                      {t("staffClaimDetail.approveCta")}
                    </Button>

                    <Button
                      variant="destructive"
                      onClick={() =>
                        openActionDialog({
                          operation: "reject",
                          title: t("staffClaimDetail.rejectTitle", { ref: claimRef }),
                          description: t("staffClaimDetail.rejectDesc"),
                          confirmLabel: t("staffClaimDetail.rejectCta"),
                          tone: "destructive",
                        })
                      }
                    >
                      {t("staffClaimDetail.rejectCta")}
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
                          title={t("staffClaimDetail.reservedTitle")}
                          actions={
                            activePickup ? (
                              <RouterLinkButton
                                to={`/staff/${org}/handovers/${activePickup.publicId}/release`}
                                variant="primary"
                                size="sm"
                              >
                                {t("staffClaimDetail.verifyReleaseBtn", { pkp: shortRef("PKP", activePickup.publicId) })}
                              </RouterLinkButton>
                            ) : (
                              <RouterLinkButton
                                to={`/staff/${org}/handovers?claim=${claim.publicId}`}
                                variant="primary"
                                size="sm"
                              >
                                {t("staffClaimDetail.schedulePickupBtn")}
                              </RouterLinkButton>
                            )
                          }
                        >
                          <span>
                            {activePickup
                              ? t("staffClaimDetail.reservedScheduledDesc", {
                                  pkp: shortRef("PKP", activePickup.publicId),
                                  time: formatDateTime(activePickup.scheduledFor),
                                })
                              : t("staffClaimDetail.reservedUnscheduledDesc")}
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
                            title: t("staffClaimDetail.indepApprovedTitle", { ref: claimRef }),
                            description: t("staffClaimDetail.indepApprovedDesc"),
                            confirmLabel: t("staffClaimDetail.indepCta"),
                            tone: "default",
                          })
                        }
                      >
                        {t("staffClaimDetail.recordIndepBtn")}
                      </Button>
                      <Button
                        variant="destructive"
                        onClick={() =>
                          openActionDialog({
                            operation: "revoke",
                            title: t("staffClaimDetail.revokeTitle", { ref: claimRef }),
                            description: t("staffClaimDetail.revokeDesc", {
                              item: shortRef("ITM", claim.foundItem),
                            }),
                            confirmLabel: t("staffClaimDetail.revokeCta"),
                            tone: "destructive",
                          })
                        }
                      >
                        {t("staffClaimDetail.revokeCta")}
                      </Button>
                    </div>
                  </div>
                )}
              </div>
            )}

            {claim.status !== "submitted" && claim.status !== "under_review" && claim.status !== "approved" && (
              <div className={styles.tintedPanel}>
                <span className="type-label-sm">
                  {t("staffClaimDetail.closedHeading", { status: claimBadge.label })}
                </span>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("staffClaimDetail.closedBody")}
                </p>
                {claimPickups.length > 0 && (
                  <div className={styles.actionGroup}>
                    {claimPickups.map((p) => {
                      const pb = localizedPickupStatusBadge(p.status, translateDynamicKey);
                      return (
                        <RouterLinkButton
                          key={p.publicId}
                          to={`/staff/${org}/handovers/${p.publicId}/release`}
                          variant="secondary"
                          size="sm"
                        >
                          {t("staffClaimDetail.inspectHandover", {
                            pkp: shortRef("PKP", p.publicId),
                            status: pb.label,
                          })}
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
        confirmLabel={pendingAction?.confirmLabel ?? t("action.confirm")}
        tone={pendingAction?.tone ?? "default"}
        busy={executingCommand}
      />
    </div>
  );
}
