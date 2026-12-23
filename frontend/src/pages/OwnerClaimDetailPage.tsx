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
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import {
  localizedCategoryTitle,
  localizedClaimStatusBadge,
  localizedDateRange,
  localizedPickupStatusLabel,
  useI18n,
  type TranslationKey,
} from "../i18n";
import styles from "../features/claims/claims.module.css";

function statusGuidance(
  status: OwnerClaim["status"],
  t: (key: TranslationKey) => string,
): {
  tone: "info" | "warning" | "success" | "error";
  title: string;
  body: string;
} {
  switch (status) {
    case "submitted":
      return {
        tone: "info",
        title: t("claimDetail.submittedTitle"),
        body: t("claimDetail.submittedBody"),
      };
    case "under_review":
      return {
        tone: "warning",
        title: t("claimDetail.underReviewTitle"),
        body: t("claimDetail.underReviewBody"),
      };
    case "approved":
      return {
        tone: "success",
        title: t("claimDetail.approvedTitle"),
        body: t("claimDetail.approvedBody"),
      };
    case "fulfilled":
      return {
        tone: "success",
        title: t("claimDetail.fulfilledTitle"),
        body: t("claimDetail.fulfilledBody"),
      };
    case "rejected":
      return {
        tone: "error",
        title: t("claimDetail.rejectedTitle"),
        body: t("claimDetail.rejectedBody"),
      };
    case "withdrawn":
      return {
        tone: "info",
        title: t("claimDetail.withdrawnTitle"),
        body: t("claimDetail.withdrawnBody"),
      };
    case "expired":
      return {
        tone: "warning",
        title: t("claimDetail.expiredTitle"),
        body: t("claimDetail.expiredBody"),
      };
    case "cancelled":
      return {
        tone: "info",
        title: t("claimDetail.cancelledTitle"),
        body: t("claimDetail.cancelledBody"),
      };
  }
}

export function OwnerClaimDetailPage() {
  const { locale, t, translateDynamicKey, biText, formatDateTime } = useI18n();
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
        setLoadError(t("claimDetail.invalidId"));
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
          setLoadError(t("claimDetail.loadErr"));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [claimId, refresh, t, validClaimId],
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
      setEvidenceError(t("claimDetail.evidenceNeedInput"));
      return;
    }
    if ([...trimmed].length > MAX_CLAIM_STATEMENT_CHARS) {
      setEvidenceError(t("claimDetail.statementLenErr", { max: MAX_CLAIM_STATEMENT_CHARS }));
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
      setEvidenceNotice(t("claimDetail.evidenceSaved"));
      await loadClaim(true);
    } catch (err) {
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setEvidenceError(err.message);
      } else {
        setEvidenceError(t("claimDetail.evidenceSubmitErr"));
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
        setWithdrawError(t("claimDetail.withdrawErr"));
      }
    } finally {
      setWithdrawing(false);
    }
  }

  const claimRef = validClaimId ? shortRef("CLM", claimId) : t("claimDetail.fallbackHeading");
  const badge = claim
    ? localizedClaimStatusBadge(claim.status, translateDynamicKey)
    : { label: t("state.loading"), tone: "neutral" as const };
  const canModify = claim ? EVIDENCE_EDITABLE_CLAIM_STATUSES.has(claim.status) : false;
  const guidance = claim ? statusGuidance(claim.status, t) : null;

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("claimNew.breadOwner"), onClick: () => navigate("/owner") },
            { label: t("claimNew.breadClaims"), onClick: () => navigate("/owner/claims") },
            { label: claimRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                {t("claimDetail.eyebrow")}
              </span>
              {claim && <StatusBadge label={badge.label} tone={badge.tone} />}
            </div>
            <h1 className="type-headline-lg">{claimRef}</h1>
            {claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                {t("claimDetail.metaLine", {
                  created: formatDateTime(claim.createdAt),
                  updated: formatDateTime(claim.updatedAt),
                  item: shortRef("ITM", claim.foundItem),
                })}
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
              {t("action.refresh")}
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
                {t("claimDetail.withdrawBtn")}
              </Button>
            )}
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={3} label={t("claimDetail.loadingLabel")} />
      ) : loadError || !claim ? (
        <ErrorState
          eyebrow={t("claimDetail.errEyebrow")}
          title={t("claimDetail.errTitle")}
          description={loadError ?? t("claimDetail.errDescFallback")}
          onRetry={validClaimId ? () => void loadClaim(false) : undefined}
          actions={
            <RouterLinkButton to="/owner/claims" variant="primary" size="sm">
              {t("claimDetail.backMyClaims")}
            </RouterLinkButton>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          <section aria-label={t("claimDetail.statusSummaryAria")}>
            <h2 className="sr-only">{t("claimDetail.statusSummaryAria")}</h2>
            {guidance && (
              <Alert tone={guidance.tone} title={guidance.title}>
                <span>{guidance.body}</span>
                {(claim.status === "approved" || claim.status === "fulfilled") && pickups.length > 0 && (
                  <div style={{ marginTop: "var(--space-xs)" }} className={styles.actionGroup}>
                    <span>
                      {t("claimDetail.recordedPickup", { ref: shortRef("PKP", pickups[0].publicId) })}{" "}
                      <strong>{localizedPickupStatusLabel(pickups[0].status, translateDynamicKey)}</strong>
                      {pickups[0].scheduledFor ? ` · ${formatDateTime(pickups[0].scheduledFor)}` : ""}
                    </span>
                    <RouterLinkButton to={`/owner/handover/${pickups[0].publicId}`} variant="secondary" size="sm">
                      {t("claimDetail.viewPickupDetails")}
                    </RouterLinkButton>
                    {(claim.status === "fulfilled" || pickups[0].status === "completed") && (
                      <RouterLinkButton to="/owner/recovery" variant="quiet" size="sm">
                        {t("claimDetail.recoveryHistory")}
                      </RouterLinkButton>
                    )}
                  </div>
                )}
              </Alert>
            )}

            {withdrawError && (
              <Alert tone="error" title={t("claimDetail.withdrawFailTitle")}>
                <span>{withdrawError}</span>
              </Alert>
            )}
          </section>

          <div className={styles.twoColSplit}>
            {/* Left Column: Item summary + Linked Report + Request Markers */}
            <aside className={styles.stackMd} aria-label={t("claimDetail.asideAria")}>
              <section className={styles.archivalPanel}>
                <div className={styles.evidenceHeader}>
                  <h2 className="type-title-md">{t("claimDetail.matchedItemRef")}</h2>
                  <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                    {shortRef("ITM", claim.foundItem)}
                  </span>
                </div>

                {itemDetail ? (
                  <>
                    {itemDetail.previews.length > 0 && (
                      <ImagePreview
                        src={itemDetail.previews[0]}
                        alt={t("claimDetail.matchedItemAlt", { category: localizedCategoryTitle(itemDetail.category, locale) })}
                        aspectRatio="4/3"
                        caption={t("claimNew.previewCaption")}
                      />
                    )}
                    <p className="type-label-lg" style={{ margin: 0 }}>
                      {locale === "ml"
                        ? localizedCategoryTitle(itemDetail.category, locale)
                        : itemDetail.category.nameMl
                          ? `${itemDetail.category.nameEn} (${itemDetail.category.nameMl})`
                          : itemDetail.category.nameEn}
                    </p>
                    {(itemDetail.descriptionEn || itemDetail.descriptionMl) && (
                      <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                        {biText(itemDetail.descriptionEn, itemDetail.descriptionMl)}
                      </p>
                    )}
                    {itemDetail.descriptionEn && itemDetail.descriptionMl && (
                      <p
                        lang={locale === "ml" ? "en" : "ml"}
                        className={["type-body-sm", styles.wrapText].join(" ")}
                        style={{ margin: 0, color: "var(--color-on-surface-variant)" }}
                      >
                        {locale === "ml" ? itemDetail.descriptionEn : itemDetail.descriptionMl}
                      </p>
                    )}
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      {t("claimNew.approxZone")}: {itemDetail.location.label}
                    </p>
                    <RouterLinkButton to={`/search/match/${claim.foundItem}`} variant="secondary" size="sm">
                      {t("claimDetail.viewPublicItem")}
                    </RouterLinkButton>
                  </>
                ) : (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    {t("claimDetail.publicWithheld")}
                  </p>
                )}
              </section>

              {claim.lostReport && (
                <section className={styles.archivalPanel}>
                  <div className={styles.evidenceHeader}>
                    <h2 className="type-title-md">{t("claimDetail.linkedReportHeading")}</h2>
                    <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                      {shortRef("RPT", claim.lostReport)}
                    </span>
                  </div>
                  {linkedReport ? (
                    <>
                      {(linkedReport.descriptionEn || linkedReport.descriptionMl) && (
                        <p className={["type-body-sm", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                          {biText(linkedReport.descriptionEn, linkedReport.descriptionMl)}
                        </p>
                      )}
                      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                        {t("claimDetail.lostWindow", {
                          window: localizedDateRange(linkedReport.lostFrom, linkedReport.lostUntil, locale, t),
                        })}
                      </p>
                    </>
                  ) : (
                    <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                      {t("claimDetail.linkedReportUnavailable")}
                    </p>
                  )}
                  <Link to={`/owner/reports/${claim.lostReport}`} className={styles.inlineLink}>
                    {t("claimDetail.openLinkedReport")}
                  </Link>
                </section>
              )}

              <section className={styles.archivalPanel} aria-labelledby="requests-heading">
                <h2 id="requests-heading" className="type-title-md">
                  {t("claimDetail.requestsHeading")}
                </h2>
                {requests.length === 0 ? (
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    {t("claimDetail.noRequests")}
                  </p>
                ) : (
                  <ul className={styles.timelineList}>
                    {requests.map((req, index) => (
                      <li
                        key={`${req.createdAt}-${index}`}
                        className={[styles.timelineEntry, styles.timelineEntryCurrent].join(" ")}
                      >
                        <span className="type-label-sm">
                          {t("claimDetail.requestEntryTitle", { time: formatDateTime(req.createdAt) })}
                        </span>
                        <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                          {t("claimDetail.requestEntryBody")}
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
                    {t("claimDetail.submittedEvidenceHeading", { count: evidence.length })}
                  </h2>
                </div>

                {evidence.length === 0 ? (
                  <EmptyState
                    eyebrow={t("claimDetail.evidenceEyebrow")}
                    title={t("claimDetail.noEvidenceTitle")}
                    description={
                      canModify
                        ? t("claimDetail.noEvidenceEditable")
                        : t("claimDetail.noEvidenceClosed")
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
                              {t("claimDetail.photoOnlyEntry")}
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
                    {t("claimDetail.addEvidenceHeading")}
                  </h2>
                  {evidenceNotice && (
                    <Alert tone="success" title={t("claimDetail.evidenceSavedTitle")} onDismiss={() => setEvidenceNotice(null)}>
                      <span>{evidenceNotice}</span>
                    </Alert>
                  )}
                  {evidenceError && (
                    <Alert tone="error" title={t("claimDetail.evidenceAddErrTitle")}>
                      <span>{evidenceError}</span>
                    </Alert>
                  )}
                  <form onSubmit={(e) => void handleAddEvidence(e)} className={styles.stackMd} noValidate>
                    <Textarea
                      label={t("claimDetail.addStatementLabel")}
                      placeholder={t("claimDetail.addStatementPlaceholder")}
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
                      label={t("claimDetail.addPhotoLabel")}
                      value={attachmentFile}
                      onChange={(file) => {
                        setAttachmentFile(file);
                        setEvidenceError(null);
                      }}
                      onValidationError={(err) => setUploadError(err?.message)}
                      error={uploadError}
                      disabled={submittingEvidence}
                      privacyNotice={t("claimDetail.addPhotoPrivacy")}
                    />
                    <div className={styles.actionGroup}>
                      <Button
                        type="submit"
                        variant="primary"
                        busy={submittingEvidence}
                        loadingText={t("claimNew.uploadingEvidence")}
                        leftIcon={<Icon name="upload" size={16} />}
                      >
                        {t("claimDetail.submitAdditionalBtn")}
                      </Button>
                    </div>
                  </form>
                </section>
              ) : (
                <div className={styles.tintedPanel}>
                  <span className="type-label-sm">{t("claimDetail.evidenceLockedTitle")}</span>
                  <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                    {t("claimDetail.evidenceLockedBody")}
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
        title={t("claimDetail.withdrawDialogTitle", { ref: claimRef })}
        description={t("claimDetail.withdrawDialogDesc")}
        confirmLabel={t("claimDetail.withdrawBtn")}
        tone="destructive"
        busy={withdrawing}
      />
    </div>
  );
}
