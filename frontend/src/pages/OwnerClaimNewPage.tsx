import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  ACTIVE_CLAIM_STATUSES,
  addOwnerClaimEvidence,
  createOwnerClaim,
  listAllOwnerClaims,
  MAX_CLAIM_STATEMENT_CHARS,
  type OwnerClaim,
} from "../api/claimsApi";
import {
  CatalogApiError,
  getCatalogItemDetail,
  ITEM_UNAVAILABLE_MESSAGE,
  type CatalogItemDetail,
} from "../api/catalogApi";
import {
  listAllLostReports,
  listCategories,
  OwnerApiError,
  type CategoryItem,
  type LostReport,
} from "../api/ownerReportsApi";
import { isValidUuid } from "../auth/sessionContract";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Button,
  ConfirmationDialog,
  ErrorState,
  FieldError,
  Icon,
  ImagePreview,
  ImageUpload,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../components";
import {
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import {
  localizedCategoryById,
  localizedCategoryTitle,
  localizedClaimStatusBadge,
  localizedReportHeading,
  useI18n,
  type Locale,
  type TranslationKey,
} from "../i18n";
import styles from "../features/claims/claims.module.css";

function isReportEligible(report: LostReport): boolean {
  return report.status !== "withdrawn" && report.status !== "expired";
}

export function OwnerClaimNewPage() {
  const { locale, t, translateDynamicKey, biText } = useI18n();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { session, refresh } = useAuth();
  const rawItemId = (searchParams.get("item") ?? "").trim();
  const hasValidItemId = isValidUuid(rawItemId);

  const [itemDetail, setItemDetail] = useState<CatalogItemDetail | null>(null);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [eligibleReports, setEligibleReports] = useState<LostReport[]>([]);
  const [existingActiveClaim, setExistingActiveClaim] = useState<OwnerClaim | null>(null);
  const [reportsError, setReportsError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [itemError, setItemError] = useState<CatalogApiError | null>(null);

  const [selectedReportId, setSelectedReportId] = useState("");
  const [statement, setStatement] = useState("");
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);
  const [uploadError, setUploadError] = useState<string | undefined>(undefined);
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [createdClaim, setCreatedClaim] = useState<OwnerClaim | null>(null);
  const [evidenceFailedAfterCreate, setEvidenceFailedAfterCreate] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  const resetFormState = useCallback(() => {
    setSelectedReportId("");
    setStatement("");
    setAttachmentFile(null);
    setUploadError(undefined);
    setFormErrors({});
    setConfirmOpen(false);
    setSubmitError(null);
    setCreatedClaim(null);
    setEvidenceFailedAfterCreate(false);
  }, []);

  const tRef = useRef(t);
  tRef.current = t;
  const loadContext = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setItemError(null);
    setReportsError(null);
    setItemDetail(null);
    setExistingActiveClaim(null);

    if (!rawItemId || !hasValidItemId) {
      setItemError(
        new CatalogApiError(
          400,
          "invalid_id",
          rawItemId ? ITEM_UNAVAILABLE_MESSAGE : t("claimNew.missingItem"),
        ),
      );
      setLoading(false);
      return;
    }

    try {
      const [detailRes, catsRes, reportsRes, claimsRes] = await Promise.allSettled([
        getCatalogItemDetail(rawItemId, controller.signal),
        listCategories(controller.signal),
        listAllLostReports(controller.signal),
        listAllOwnerClaims(controller.signal),
      ]);

      if (controller.signal.aborted) return;

      if (detailRes.status === "rejected") {
        const err = detailRes.reason;
        if (err instanceof CatalogApiError) {
          if (err.code === "forbidden") void refresh();
          setItemError(err);
        } else {
          setItemError(
            new CatalogApiError(0, "network", tRef.current("claimNew.networkErr")),
          );
        }
        setLoading(false);
        return;
      }

      setItemDetail(detailRes.value);

      if (catsRes.status === "fulfilled") {
        setCategories(catsRes.value);
      }
      if (reportsRes.status === "fulfilled") {
        setEligibleReports(reportsRes.value.items.filter(isReportEligible));
      } else {
        setReportsError(tRef.current("claimNew.reportsLoadWarn"));
      }

      if (claimsRes.status === "fulfilled") {
        const match = claimsRes.value.items.find(
          (c) => c.foundItem === rawItemId && ACTIVE_CLAIM_STATUSES.has(c.status),
        );
        setExistingActiveClaim(match ?? null);
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [hasValidItemId, rawItemId, refresh]);

  useEffect(() => {
    if (session.status !== "authenticated") {
      resetFormState();
      setItemDetail(null);
      setEligibleReports([]);
      setExistingActiveClaim(null);
      return;
    }
    resetFormState();
    void loadContext();
    return () => abortRef.current?.abort();
  }, [loadContext, resetFormState, session.status]);

  const reportOptions = useMemo(
    () =>
      eligibleReports.map((report) => ({
        value: report.publicId,
        label: `${shortRef("RPT", report.publicId)} · ${localizedReportHeading(report, categories, locale, t)}`,
      })),
    [categories, eligibleReports, locale, t],
  );

  function validateEvidenceInputs(): boolean {
    const nextErrors: Record<string, string> = {};
    const trimmed = statement.trim();
    const charCount = [...trimmed].length;

    if (uploadError) {
      nextErrors.source = uploadError;
    }
    if (!trimmed && !attachmentFile) {
      nextErrors.evidence = t("claimNew.evidenceRequiredErr");
    }
    if (charCount > MAX_CLAIM_STATEMENT_CHARS) {
      nextErrors.statement = t("claimNew.statementLenErr", { max: MAX_CLAIM_STATEMENT_CHARS });
    }
    if (selectedReportId && !eligibleReports.some((r) => r.publicId === selectedReportId)) {
      nextErrors.lost_report = t("claimNew.reportInvalidErr");
    }

    setFormErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  }

  function handleOpenConfirmation(e: React.FormEvent) {
    e.preventDefault();
    setSubmitError(null);
    if (!itemDetail) return;
    if (validateEvidenceInputs()) {
      setConfirmOpen(true);
    }
  }

  async function submitEvidenceStep(claim: OwnerClaim): Promise<boolean> {
    try {
      await addOwnerClaimEvidence(claim.publicId, {
        statement,
        source: attachmentFile,
      });
      setEvidenceFailedAfterCreate(false);
      navigate(`/owner/claims/${claim.publicId}`, { replace: true });
      return true;
    } catch (err) {
      setCreatedClaim(claim);
      setEvidenceFailedAfterCreate(true);
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setFormErrors((prev) => ({ ...prev, ...err.fields }));
        setSubmitError(err.message);
      } else {
        setSubmitError(t("claimNew.evidenceAfterCreateErr"));
      }
      return false;
    }
  }

  async function handleConfirmSubmission() {
    if (!itemDetail || submitting) return;
    setSubmitting(true);
    setSubmitError(null);

    try {
      if (createdClaim) {
        await submitEvidenceStep(createdClaim);
        return;
      }

      let targetClaim: OwnerClaim;
      try {
        targetClaim = await createOwnerClaim(
          itemDetail.publicId,
          selectedReportId ? selectedReportId : null,
        );
        setCreatedClaim(targetClaim);
      } catch (err) {
        if (err instanceof OwnerApiError && err.status === 0) {
          // Network response was uncertain: check whether the claim was created before retrying.
          try {
            const recent = await listAllOwnerClaims();
            const found = recent.items.find(
              (c) => c.foundItem === itemDetail.publicId && ACTIVE_CLAIM_STATUSES.has(c.status),
            );
            if (found) {
              setCreatedClaim(found);
              await submitEvidenceStep(found);
              return;
            }
          } catch {
            // Fall through to standard connection error below.
          }
        }

        setConfirmOpen(false);
        if (err instanceof OwnerApiError) {
          if (err.status === 401 || err.status === 403) void refresh();
          setFormErrors((prev) => ({ ...prev, ...err.fields }));
          if (err.code === "duplicate_active_claim") {
            setSubmitError(t("claimNew.duplicateActiveErr"));
            try {
              const latest = await listAllOwnerClaims();
              const existing = latest.items.find(
                (c) => c.foundItem === itemDetail.publicId && ACTIVE_CLAIM_STATUSES.has(c.status),
              );
              if (existing) setExistingActiveClaim(existing);
            } catch {
              // Ignore secondary lookup error.
            }
          } else {
            setSubmitError(err.message);
          }
        } else {
          setSubmitError(t("claimNew.submitGenericErr"));
        }
        return;
      }

      setConfirmOpen(false);
      await submitEvidenceStep(targetClaim);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRetryEvidenceOnly() {
    if (!createdClaim || submitting) return;
    if (!validateEvidenceInputs()) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      await submitEvidenceStep(createdClaim);
    } finally {
      setSubmitting(false);
    }
  }

  const itemRef = hasValidItemId ? shortRef("ITM", rawItemId) : t("claimNew.unknownItemRef");
  const categoryLabel = itemDetail
    ? locale === "ml"
      ? localizedCategoryTitle(itemDetail.category, locale)
      : itemDetail.category.nameMl
        ? `${itemDetail.category.nameEn} (${itemDetail.category.nameMl})`
        : itemDetail.category.nameEn
    : "";

  const secondaryDescription =
    itemDetail && itemDetail.descriptionEn && itemDetail.descriptionMl
      ? locale === "ml"
        ? itemDetail.descriptionEn
        : itemDetail.descriptionMl
      : "";
  const secondaryLang = locale === "ml" ? "en" : "ml";

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("claimNew.breadOwner"), onClick: () => navigate("/owner") },
            { label: t("claimNew.breadClaims"), onClick: () => navigate("/owner/claims") },
            { label: t("claimNew.breadClaimItem", { ref: itemRef }) },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              {t("claimNew.eyebrow")}
            </span>
            <h1 className="type-headline-lg">{t("claimNew.title")}</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("claimNew.subtitle")}
            </p>
          </div>
          <div className={styles.headerActions}>
            <RouterLinkButton to="/search" variant="secondary" size="sm">
              {t("claimNew.backSearch")}
            </RouterLinkButton>
            <RouterLinkButton to="/owner/claims" variant="quiet" size="sm">
              {t("claimNew.myClaims")}
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <div aria-label={t("claimNew.loadingAria")}>
          <Skeleton variant="card" count={2} label={t("claimNew.loadingLabel")} />
        </div>
      ) : itemError || !itemDetail ? (
        <ErrorState
          eyebrow={itemError?.code === "network" ? t("claimNew.errNetworkEyebrow") : t("claimNew.errItemEyebrow")}
          title={
            itemError?.code === "network"
              ? t("claimNew.errNetworkTitle")
              : t("claimNew.errItemTitle")
          }
          description={itemError?.message ?? ITEM_UNAVAILABLE_MESSAGE}
          onRetry={hasValidItemId ? () => void loadContext() : undefined}
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/search" variant="primary" size="sm">
                {t("claimNew.returnAiSearch")}
              </RouterLinkButton>
              <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
                {t("claimNew.viewMyClaims")}
              </RouterLinkButton>
            </div>
          }
        />
      ) : (
        <div className={styles.twoColSplit}>
          {/* Left: Live Matched Catalog Item Summary */}
          <aside className={styles.stackMd} aria-label={t("claimNew.asideAria")}>
            <section className={styles.archivalPanel}>
              <div className={styles.evidenceHeader}>
                <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                  {itemRef}
                </span>
                <StatusBadge label={t("claimNew.listedForClaim")} tone="success" icon="check-circle" />
              </div>

              <h2 className={["type-title-lg", styles.wrapText].join(" ")}>{categoryLabel}</h2>

              {itemDetail.previews.length > 0 ? (
                <ImagePreview
                  src={itemDetail.previews[0]}
                  alt={t("claimNew.previewAlt", { category: categoryLabel, ref: itemRef })}
                  aspectRatio="4/3"
                  caption={t("claimNew.previewCaption")}
                />
              ) : (
                <ImagePreview
                  src={null}
                  alt={t("claimNew.withheldAlt")}
                  aspectRatio="4/3"
                  fallbackLabel={t("claimNew.withheldLabel")}
                />
              )}

              {(itemDetail.descriptionEn || itemDetail.descriptionMl) && (
                <p className={["type-body-md", styles.wrapText].join(" ")}>
                  {biText(itemDetail.descriptionEn, itemDetail.descriptionMl)}
                </p>
              )}
              {secondaryDescription && (
                <p
                  lang={secondaryLang}
                  className={["type-body-sm", styles.wrapText].join(" ")}
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {secondaryDescription}
                </p>
              )}

              <dl className={styles.metaGrid}>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">{t("claimNew.approxZone")}</dt>
                  <dd className="type-body-sm">{itemDetail.location.label}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">{t("claimNew.verificationStep")}</dt>
                  <dd className="type-body-sm">{t("claimNew.indepReviewRequired")}</dd>
                </div>
              </dl>

              <div className={styles.privacyNote}>
                <Icon name="lock" size={16} />
                <span className="type-body-sm">
                  {t("claimNew.privacyNote")}
                </span>
              </div>
            </section>
          </aside>

          {/* Right: Ownership Evidence & Confirmation Form */}
          <section className={styles.archivalPanel} aria-labelledby="claim-form-heading">
            <h2 id="claim-form-heading" className="type-headline-md">
              {t("claimNew.formHeading")}
            </h2>

            {existingActiveClaim && !createdClaim && (
              <Alert
                tone="warning"
                title={t("claimNew.activeClaimTitle")}
                actions={
                  <RouterLinkButton to={`/owner/claims/${existingActiveClaim.publicId}`} variant="secondary" size="sm">
                    {t("claimNew.openExistingBtn", { ref: shortRef("CLM", existingActiveClaim.publicId) })}
                  </RouterLinkButton>
                }
              >
                <span>
                  {t("claimNew.activeClaimBody", {
                    status: localizedClaimStatusBadge(existingActiveClaim.status, translateDynamicKey).label.toLowerCase(),
                    ref: itemRef,
                  })}
                </span>
              </Alert>
            )}

            {evidenceFailedAfterCreate && createdClaim && (
              <Alert
                tone="warning"
                title={t("claimNew.retryTitle", { ref: shortRef("CLM", createdClaim.publicId) })}
                actions={
                  <div className={styles.actionGroup}>
                    <Button
                      variant="primary"
                      size="sm"
                      busy={submitting}
                      loadingText={t("claimNew.uploadingEvidence")}
                      onClick={() => void handleRetryEvidenceOnly()}
                    >
                      {t("claimNew.retryEvidenceBtn")}
                    </Button>
                    <RouterLinkButton to={`/owner/claims/${createdClaim.publicId}`} variant="secondary" size="sm">
                      {t("claimNew.openClaimWorkspace")}
                    </RouterLinkButton>
                  </div>
                }
              >
                <span>
                  {t("claimNew.retryBody")}
                </span>
              </Alert>
            )}

            {submitError && !evidenceFailedAfterCreate && (
              <Alert tone="error" title={t("claimNew.submitFailTitle")}>
                <span>{submitError}</span>
              </Alert>
            )}

            {reportsError && (
              <Alert tone="info" title={t("claimNew.reportsFailTitle")}>
                <span>{reportsError}</span>
              </Alert>
            )}

            <form onSubmit={handleOpenConfirmation} className={styles.stackMd} noValidate>
              <Select
                label={t("claimNew.linkReportLabel")}
                optionalText={t("claimNew.optional")}
                value={selectedReportId}
                onChange={(e) => {
                  setSelectedReportId(e.target.value);
                  setFormErrors((prev) => {
                    const next = { ...prev };
                    delete next.lost_report;
                    return next;
                  });
                }}
                options={[
                  { value: "", label: t("claimNew.noLinkedReport") },
                  ...reportOptions,
                ]}
                error={formErrors.lost_report}
                disabled={submitting || Boolean(createdClaim)}
                hint={
                  eligibleReports.length === 0
                    ? t("claimNew.noEligibleReportsHint")
                    : t("claimNew.eligibleReportsHint")
                }
              />

              <Textarea
                label={t("claimNew.detailsLabel")}
                placeholder={t("claimNew.detailsPlaceholder")}
                value={statement}
                onChange={(e) => {
                  setStatement(e.target.value);
                  setFormErrors((prev) => {
                    const next = { ...prev };
                    delete next.statement;
                    delete next.evidence;
                    return next;
                  });
                }}
                rows={5}
                showCount
                softMaxLength={MAX_CLAIM_STATEMENT_CHARS}
                error={formErrors.statement ?? formErrors.evidence}
                disabled={submitting}
                hint={t("claimNew.detailsHint")}
              />

              <ImageUpload
                label={t("claimNew.photoLabel")}
                value={attachmentFile}
                onChange={(file) => {
                  setAttachmentFile(file);
                  setFormErrors((prev) => {
                    const next = { ...prev };
                    delete next.source;
                    delete next.evidence;
                    return next;
                  });
                }}
                onValidationError={(err) => setUploadError(err?.message)}
                error={formErrors.source ?? uploadError}
                disabled={submitting}
                hint={t("claimNew.photoHint")}
                privacyNotice={t("claimNew.photoPrivacy")}
              />

              <FieldError message={formErrors.found_item} />

              <div className={styles.tintedPanel}>
                <span className="type-label-sm">{t("claimNew.afterTitle")}</span>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("claimNew.afterBodyPrefix")}{" "}
                  <strong>{translateDynamicKey("status.claim.submitted", "Submitted")}</strong>
                  {t("claimNew.afterBodySuffix")}
                </p>
              </div>

              <div className={styles.actionGroup}>
                {createdClaim ? (
                  <Button
                    type="button"
                    variant="primary"
                    busy={submitting}
                    loadingText={t("claimNew.retryingEvidence")}
                    onClick={() => void handleRetryEvidenceOnly()}
                  >
                    {t("claimNew.retryClaimBtn", { ref: shortRef("CLM", createdClaim.publicId) })}
                  </Button>
                ) : (
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={submitting || Boolean(existingActiveClaim)}
                    leftIcon={<Icon name="shield-check" size={18} />}
                  >
                    {t("claimNew.reviewSubmitBtn")}
                  </Button>
                )}
                <Link to={`/search/match/${itemDetail.publicId}`} className={styles.inlineLink}>
                  {t("claimNew.returnMatchDetails")}
                </Link>
              </div>
            </form>
          </section>
        </div>
      )}

      <ConfirmationDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => void handleConfirmSubmission()}
        title={t("claimNew.confirmTitle")}
        description={t("claimNew.confirmDesc", {
          ref: itemRef,
          category: categoryLabel || t("claimNew.listedItemFallback"),
        })}
        confirmLabel={t("claimNew.confirmCta")}
        busy={submitting}
      >
        <div className={styles.stackSm}>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>{t("claimNew.summaryReport")}</strong>{" "}
            {selectedReportId ? formatReportSummary(selectedReportId, eligibleReports, categories, locale, t) : t("claimNew.summaryNone")}
          </p>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>{t("claimNew.summaryEvidence")}</strong>{" "}
            {statement.trim()
              ? t("claimNew.summaryChars", { count: [...statement.trim()].length })
              : t("claimNew.summaryNoText")}
          </p>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>{t("claimNew.summaryPhoto")}</strong>{" "}
            {attachmentFile ? t("claimNew.summaryPhotoAttached", { name: attachmentFile.name }) : t("claimNew.summaryNoPhoto")}
          </p>
          <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
            {t("claimNew.confirmDisclaimer")}
          </p>
        </div>
      </ConfirmationDialog>
    </div>
  );
}

function formatReportSummary(
  reportId: string,
  reports: readonly LostReport[],
  categories: readonly CategoryItem[],
  locale: Locale,
  t: (key: TranslationKey) => string,
): string {
  const found = reports.find((r) => r.publicId === reportId);
  if (!found) return shortRef("RPT", reportId);
  return `${shortRef("RPT", found.publicId)} · ${localizedCategoryById(found.category, categories, locale, t)}`;
}
