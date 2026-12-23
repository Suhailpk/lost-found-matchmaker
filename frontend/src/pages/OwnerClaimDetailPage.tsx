import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getCatalogItemDetail, type CatalogItemDetail } from "../api/catalogApi";
import {
  addOwnerClaimEvidence,
  EVIDENCE_EDITABLE_CLAIM_STATUSES,
  getOwnerClaim,
  listOwnerClaimEvidence,
  listOwnerEvidenceRequests,
  MAX_CLAIM_STATEMENT_CHARS,
  ownerClaimAttachmentUrl,
  type ClaimEvidenceItem,
  type OwnerClaim,
  type OwnerEvidenceRequestMarker,
  withdrawOwnerClaim,
} from "../api/claimsApi";
import {
  getLostReport,
  listOwnerPickups,
  type LostReport,
  type OwnerPickupSummary,
  OwnerApiError,
} from "../api/ownerReportsApi";
import { isValidUuid } from "../auth/sessionContract";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Button,
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  Icon,
  ImagePreview,
  ImageUpload,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../components";
import { EvidenceAttachmentViewer } from "../features/claims/EvidenceAttachmentViewer";
import {
  claimStatusLabel,
  formatDateRange,
  formatDateTime,
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/claims/claims.module.css";

function statusGuidance(status: OwnerClaim["status"]): {
  tone: "info" | "warning" | "success" | "error";
  title: string;
  body: string;
} {
  switch (status) {
    case "submitted":
      return {
        tone: "info",
        title: "Claim submitted to custody staff",
        body: "Your private evidence is waiting in the staff verification queue. You can attach additional evidence or withdraw the claim before a decision is made.",
      };
    case "under_review":
      return {
        tone: "warning",
        title: "Claim is under active staff review",
        body: "Custody staff are checking your distinguishing details against internal archive records. Check for any evidence request timestamps below if clarification was asked.",
      };
    case "approved":
      return {
        tone: "success",
        title: "Ownership verified & claim approved",
        body: "The matched item is reserved for you. Custody staff schedule a desk collection slot; pickup details and recovery history appear below once scheduled.",
      };
    case "fulfilled":
      return {
        tone: "success",
        title: "Handover fulfilled",
        body: "This ownership claim has been completed and the belonging was released.",
      };
    case "rejected":
      return {
        tone: "error",
        title: "Claim was not approved",
        body: "Custody staff did not verify ownership for this claim. No private notes or other claimants' details are disclosed.",
      };
    case "withdrawn":
      return {
        tone: "info",
        title: "Claim withdrawn",
        body: "You withdrew this claim. It is permanently closed and no longer reserves the item.",
      };
    case "expired":
      return {
        tone: "warning",
        title: "Claim expired",
        body: "This claim passed its review window without completion and is now closed.",
      };
    case "cancelled":
      return {
        tone: "info",
        title: "Claim approval cancelled",
        body: "This claim was cancelled after earlier approval and is now closed.",
      };
  }
}

export function OwnerClaimDetailPage() {
  const { claimId = "" } = useParams();
  const navigate = useNavigate();
  const { session, refresh } = useAuth();
  const validClaimId = isValidUuid(claimId);

  const [claim, setClaim] = useState<OwnerClaim | null>(null);
  const [evidence, setEvidence] = useState<ClaimEvidenceItem[]>([]);
  const [requests, setRequests] = useState<OwnerEvidenceRequestMarker[]>([]);
  const [itemDetail, setItemDetail] = useState<CatalogItemDetail | null>(null);
  const [linkedReport, setLinkedReport] = useState<LostReport | null>(null);
  const [pickups, setPickups] = useState<OwnerPickupSummary[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [statement, setStatement] = useState("");
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);
  const [uploadError, setUploadError] = useState<string | undefined>(undefined);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);
  const [evidenceNotice, setEvidenceNotice] = useState<string | null>(null);
  const [submittingEvidence, setSubmittingEvidence] = useState(false);

  const [withdrawOpen, setWithdrawOpen] = useState(false);
  const [withdrawing, setWithdrawing] = useState(false);
  const [withdrawError, setWithdrawError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadClaim = useCallback(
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
        const [claimData, evidenceRows, requestRows] = await Promise.all([
          getOwnerClaim(claimId, controller.signal),
          listOwnerClaimEvidence(claimId, controller.signal),
          listOwnerEvidenceRequests(claimId, controller.signal),
        ]);
        if (controller.signal.aborted) return;

        setClaim(claimData);
        setEvidence(evidenceRows);
        setRequests(requestRows);

        const [itemRes, reportRes, pickupsRes] = await Promise.allSettled([
          getCatalogItemDetail(claimData.foundItem, controller.signal),
          claimData.lostReport
            ? getLostReport(claimData.lostReport, controller.signal)
            : Promise.resolve(null),
          claimData.status === "approved" || claimData.status === "fulfilled"
            ? listOwnerPickups(controller.signal)
            : Promise.resolve({ items: [] as OwnerPickupSummary[], totalCount: 0 }),
        ]);
        if (controller.signal.aborted) return;

        setItemDetail(itemRes.status === "fulfilled" ? itemRes.value : null);
        setLinkedReport(reportRes.status === "fulfilled" ? reportRes.value : null);
        setPickups(
          pickupsRes.status === "fulfilled"
            ? pickupsRes.value.items.filter((p) => p.claim === claimData.publicId)
            : [],
        );
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof OwnerApiError) {
          if (err.status === 401 || err.status === 403) void refresh();
          setLoadError(err.message);
        } else {
          setLoadError("Unable to load ownership claim details right now.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [claimId, refresh, validClaimId],
  );

  useEffect(() => {
    if (session.status !== "authenticated") {
      setClaim(null);
      setEvidence([]);
      setRequests([]);
      setItemDetail(null);
      setLinkedReport(null);
      setPickups([]);
      return;
    }
    void loadClaim();

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void loadClaim(true);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      abortRef.current?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadClaim, session.status]);

  async function handleAddEvidence(e: React.FormEvent) {
    e.preventDefault();
    if (!claim || submittingEvidence) return;
    setEvidenceError(null);
    setEvidenceNotice(null);

    const trimmed = statement.trim();
    if (uploadError) {
      setEvidenceError(uploadError);
      return;
    }
    if (!trimmed && !attachmentFile) {
      setEvidenceError("Enter an additional written detail or attach a JPEG/PNG photo.");
      return;
    }
    if ([...trimmed].length > MAX_CLAIM_STATEMENT_CHARS) {
      setEvidenceError(`Keep your statement within ${MAX_CLAIM_STATEMENT_CHARS} characters.`);
      return;
    }

    setSubmittingEvidence(true);
    try {
      await addOwnerClaimEvidence(claim.publicId, {
        statement,
        source: attachmentFile,
      });
      setStatement("");
      setAttachmentFile(null);
      setEvidenceNotice("Additional private evidence recorded.");
      await loadClaim(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setEvidenceError(err.message);
      } else {
        setEvidenceError("Could not submit additional evidence. Please try again.");
      }
    } finally {
      setSubmittingEvidence(false);
    }
  }

  async function handleWithdraw() {
    if (!claim || withdrawing) return;
    setWithdrawing(true);
    setWithdrawError(null);
    try {
      await withdrawOwnerClaim(claim.publicId);
      setWithdrawOpen(false);
      await loadClaim(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setWithdrawError(err.message);
      } else {
        setWithdrawError("Unable to withdraw this claim right now.");
      }
    } finally {
      setWithdrawing(false);
    }
  }

  const claimRef = validClaimId ? shortRef("CLM", claimId) : "Claim";
  const badge = claim ? claimStatusLabel(claim.status) : { label: "Loading", tone: "neutral" as const };
  const canModify = claim ? EVIDENCE_EDITABLE_CLAIM_STATUSES.has(claim.status) : false;
  const guidance = claim ? statusGuidance(claim.status) : null;

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Owner workspace", onClick: () => navigate("/owner") },
            { label: "Claims", onClick: () => navigate("/owner/claims") },
            { label: claimRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                Ownership claim tracking
              </span>
              {claim && <StatusBadge label={badge.label} tone={badge.tone} />}
            </div>
            <h1 className="type-headline-lg">{claimRef}</h1>
            {claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                Submitted {formatDateTime(claim.createdAt)} · Last updated {formatDateTime(claim.updatedAt)} · Item {shortRef("ITM", claim.foundItem)}
              </p>
            )}
          </div>
          <div className={styles.headerActions}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="refresh" size={16} />}
              onClick={() => void loadClaim(false)}
              disabled={loading}
            >
              Refresh
            </Button>
            {canModify && (
              <Button
                variant="destructive"
                size="sm"
                onClick={() => {
                  setWithdrawError(null);
                  setWithdrawOpen(true);
                }}
              >
                Withdraw claim
              </Button>
            )}
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label="Loading claim verification details" />
      ) : loadError || !claim ? (
        <ErrorState
          eyebrow="Claim unavailable"
          title="Could not load ownership claim"
          description={loadError ?? "This ownership claim could not be found."}
          onRetry={validClaimId ? () => void loadClaim(false) : undefined}
          actions={
            <RouterLinkButton to="/owner/claims" variant="primary" size="sm">
              Back to my claims
            </RouterLinkButton>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          <section aria-label="Claim status summary">
            <h2 className="sr-only">Claim status summary</h2>
            {guidance && (
              <Alert tone={guidance.tone} title={guidance.title}>
                <span>{guidance.body}</span>
                {(claim.status === "approved" || claim.status === "fulfilled") && pickups.length > 0 && (
                  <div style={{ marginTop: "var(--space-xs)" }} className={styles.actionGroup}>
                    <span>
                      Recorded pickup ({shortRef("PKP", pickups[0].publicId)}):{" "}
                      <strong>{pickups[0].status.replace(/_/g, " ")}</strong>
                      {pickups[0].scheduledFor ? ` · ${formatDateTime(pickups[0].scheduledFor)}` : ""}
                    </span>
                    <RouterLinkButton to={`/owner/handover/${pickups[0].publicId}`} variant="secondary" size="sm">
                      View pickup details
                    </RouterLinkButton>
                    {(claim.status === "fulfilled" || pickups[0].status === "completed") && (
                      <RouterLinkButton to="/owner/recovery" variant="quiet" size="sm">
                        Recovery history
                      </RouterLinkButton>
                    )}
                  </div>
                )}
              </Alert>
            )}

            {withdrawError && (
              <Alert tone="error" title="Could not withdraw claim">
                <span>{withdrawError}</span>
              </Alert>
            )}
          </section>

          <div className={styles.twoColSplit}>
            {/* Left Column: Item summary + Linked Report + Request Markers */}
            <aside className={styles.stackMd} aria-label="Claim references and requests">
              <section className={styles.archivalPanel}>
                <div className={styles.evidenceHeader}>
                  <h2 className="type-title-md">Matched item reference</h2>
                  <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                    {shortRef("ITM", claim.foundItem)}
                  </span>
                </div>

                {itemDetail ? (
                  <>
                    {itemDetail.previews.length > 0 && (
                      <ImagePreview
                        src={itemDetail.previews[0]}
                        alt={`Public preview of ${itemDetail.category.nameEn}`}
                        aspectRatio="4/3"
                        caption="Sanitized public archive preview"
                      />
                    )}
                    <p className="type-label-lg" style={{ margin: 0 }}>
                      {itemDetail.category.nameMl
                        ? `${itemDetail.category.nameEn} (${itemDetail.category.nameMl})`
                        : itemDetail.category.nameEn}
                    </p>
                    {itemDetail.descriptionEn && (
                      <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                        {itemDetail.descriptionEn}
                      </p>
                    )}
                    {itemDetail.descriptionMl && (
                      <p
                        lang="ml"
                        className={["type-body-sm", styles.wrapText].join(" ")}
                        style={{ margin: 0, color: "var(--color-on-surface-variant)" }}
                      >
                        {itemDetail.descriptionMl}
                      </p>
                    )}
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      Approximate zone: {itemDetail.location.label}
                    </p>
                    <RouterLinkButton to={`/search/match/${claim.foundItem}`} variant="secondary" size="sm">
                      View public item page
                    </RouterLinkButton>
                  </>
                ) : (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    Public catalog summary is withheld because this item is reserved, withdrawn, returned, or no longer listed in the public catalog.
                  </p>
                )}
              </section>

              {claim.lostReport && (
                <section className={styles.archivalPanel}>
                  <div className={styles.evidenceHeader}>
                    <h2 className="type-title-md">Linked lost report</h2>
                    <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                      {shortRef("RPT", claim.lostReport)}
                    </span>
                  </div>
                  {linkedReport ? (
                    <>
                      {linkedReport.descriptionEn && (
                        <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          {linkedReport.descriptionEn}
                        </p>
                      )}
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        Lost window: {formatDateRange(linkedReport.lostFrom, linkedReport.lostUntil)}
                      </p>
                    </>
                  ) : (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      Linked report details are currently unavailable or redacted under retention rules.
                    </p>
                  )}
                  <Link to={`/owner/reports/${claim.lostReport}`} className={styles.inlineLink}>
                    Open linked lost report
                  </Link>
                </section>
              )}

              <section className={styles.archivalPanel} aria-labelledby="requests-heading">
                <h2 id="requests-heading" className="type-title-md">
                  Verification evidence requests
                </h2>
                {requests.length === 0 ? (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    No additional evidence requests have been logged by custody staff.
                  </p>
                ) : (
                  <ul className={styles.timelineList}>
                    {requests.map((req, index) => (
                      <li
                        key={`${req.createdAt}-${index}`}
                        className={[styles.timelineEntry, styles.timelineEntryCurrent].join(" ")}
                      >
                        <span className="type-label-sm">
                          Additional details requested · {formatDateTime(req.createdAt)}
                        </span>
                        <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                          Custody staff requested further distinguishing proof at this timestamp. Review your submitted details and add supporting evidence if your claim is active.
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </aside>

            {/* Right Column: Submitted Evidence + Add More Evidence */}
            <div className={styles.stackMd}>
              <section className={styles.archivalPanel} aria-labelledby="submitted-evidence-heading">
                <div className={styles.evidenceHeader}>
                  <h2 id="submitted-evidence-heading" className="type-headline-md">
                    Submitted private evidence ({evidence.length})
                  </h2>
                </div>

                {evidence.length === 0 ? (
                  <EmptyState
                    eyebrow="Evidence log"
                    title="No private evidence entries recorded yet"
                    description={
                      canModify
                        ? "Add written distinguishing clues or a supporting photo below so custody staff can review your claim."
                        : "No private evidence entries were attached before this claim closed."
                    }
                    icon="notes"
                  />
                ) : (
                  <div className={styles.stackMd}>
                    {evidence.map((entry, index) => {
                      const evRef = `EV-${index + 1}`;
                      return (
                        <article key={entry.publicId} className={styles.evidenceCard}>
                          <div className={styles.evidenceHeader}>
                            <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                              {evRef} · {shortRef("CLM", entry.publicId)}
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
                              Photo-only evidence entry (no written statement added).
                            </p>
                          )}
                          {entry.hasAttachment && (
                            <EvidenceAttachmentViewer
                              attachmentUrl={ownerClaimAttachmentUrl(claim.publicId, entry.publicId)}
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

              {canModify ? (
                <section className={styles.archivalPanel} aria-labelledby="add-evidence-heading">
                  <h2 id="add-evidence-heading" className="type-title-lg">
                    Add supporting evidence
                  </h2>
                  {evidenceNotice && (
                    <Alert tone="success" title="Evidence saved" onDismiss={() => setEvidenceNotice(null)}>
                      <span>{evidenceNotice}</span>
                    </Alert>
                  )}
                  {evidenceError && (
                    <Alert tone="error" title="Could not add evidence">
                      <span>{evidenceError}</span>
                    </Alert>
                  )}
                  <form onSubmit={(e) => void handleAddEvidence(e)} className={styles.stackMd} noValidate>
                    <Textarea
                      label="Additional distinguishing statement"
                      placeholder="Add any extra marks, serial characters, contents, or purchase proof details..."
                      value={statement}
                      onChange={(e) => {
                        setStatement(e.target.value);
                        setEvidenceError(null);
                      }}
                      rows={4}
                      showCount
                      softMaxLength={MAX_CLAIM_STATEMENT_CHARS}
                      disabled={submittingEvidence}
                    />
                    <ImageUpload
                      label="Additional supporting photo"
                      value={attachmentFile}
                      onChange={(file) => {
                        setAttachmentFile(file);
                        setEvidenceError(null);
                      }}
                      onValidationError={(err) => setUploadError(err?.message)}
                      error={uploadError}
                      disabled={submittingEvidence}
                      privacyNotice="Served only to you and authorized custody staff."
                    />
                    <div className={styles.actionGroup}>
                      <Button
                        type="submit"
                        variant="primary"
                        busy={submittingEvidence}
                        loadingText="Uploading evidence..."
                        leftIcon={<Icon name="upload" size={16} />}
                      >
                        Submit additional evidence
                      </Button>
                    </div>
                  </form>
                </section>
              ) : (
                <div className={styles.tintedPanel}>
                  <span className="type-label-sm">Evidence locked</span>
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    Additional evidence can only be added while a claim is Submitted or Under review.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmationDialog
        open={withdrawOpen}
        onClose={() => setWithdrawOpen(false)}
        onConfirm={() => void handleWithdraw()}
        title={`Withdraw claim ${claimRef}?`}
        description="Withdrawing permanently closes this ownership claim. You would need to submit a new claim later if the item remains available."
        confirmLabel="Withdraw claim"
        tone="destructive"
        busy={withdrawing}
      />
    </div>
  );
}
