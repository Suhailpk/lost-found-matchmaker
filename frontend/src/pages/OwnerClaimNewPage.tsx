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
  claimStatusLabel,
  formatCategoryLabel,
  shortRef,
  summarizeReportHeading,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/claims/claims.module.css";

function isReportEligible(report: LostReport): boolean {
  return report.status !== "withdrawn" && report.status !== "expired";
}

export function OwnerClaimNewPage() {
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
          rawItemId ? ITEM_UNAVAILABLE_MESSAGE : "Select a found item from search before starting an ownership claim.",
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
            new CatalogApiError(0, "network", "Unable to verify current item availability. Check your connection."),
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
        setReportsError("Saved lost reports could not be loaded; you can still submit evidence directly.");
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
        label: `${shortRef("RPT", report.publicId)} · ${summarizeReportHeading(report, categories)}`,
      })),
    [categories, eligibleReports],
  );

  function validateEvidenceInputs(): boolean {
    const nextErrors: Record<string, string> = {};
    const trimmed = statement.trim();
    const charCount = [...trimmed].length;

    if (uploadError) {
      nextErrors.source = uploadError;
    }
    if (!trimmed && !attachmentFile) {
      nextErrors.evidence = "Provide a distinguishing statement, a private supporting photograph, or both.";
    }
    if (charCount > MAX_CLAIM_STATEMENT_CHARS) {
      nextErrors.statement = `Keep your written evidence within ${MAX_CLAIM_STATEMENT_CHARS} characters.`;
    }
    if (selectedReportId && !eligibleReports.some((r) => r.publicId === selectedReportId)) {
      nextErrors.lost_report = "Select one of your available lost reports or leave this unlinked.";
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
        setSubmitError("Your claim was registered, but uploading your initial evidence failed.");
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
            setSubmitError(
              "You already have an active ownership claim for this item. Open your existing claim to review status or add evidence.",
            );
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
          setSubmitError("Unable to submit your ownership claim right now. Please try again.");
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

  const itemRef = hasValidItemId ? shortRef("ITM", rawItemId) : "Unknown item";
  const categoryLabel = itemDetail
    ? itemDetail.category.nameMl
      ? `${itemDetail.category.nameEn} (${itemDetail.category.nameMl})`
      : itemDetail.category.nameEn
    : "";

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Owner workspace", onClick: () => navigate("/owner") },
            { label: "Claims", onClick: () => navigate("/owner/claims") },
            { label: `Claim ${itemRef}` },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
              Ownership claim &amp; private evidence
            </span>
            <h1 className="type-headline-lg">Submit ownership claim</h1>
            <p className="type-body-md" style={{ color: "var(--color-on-surface-variant)" }}>
              AI matching and search previews never confirm ownership. Provide private distinguishing details so authorized staff can verify the belonging belongs to you.
            </p>
          </div>
          <div className={styles.headerActions}>
            <RouterLinkButton to="/search" variant="secondary" size="sm">
              Back to search
            </RouterLinkButton>
            <RouterLinkButton to="/owner/claims" variant="quiet" size="sm">
              My claims
            </RouterLinkButton>
          </div>
        </div>
      </header>

      {loading ? (
        <div aria-label="Checking catalog item availability">
          <Skeleton variant="card" count={2} label="Verifying live catalog availability" />
        </div>
      ) : itemError || !itemDetail ? (
        <ErrorState
          eyebrow={itemError?.code === "network" ? "Archive unreachable" : "Item unavailable"}
          title={
            itemError?.code === "network"
              ? "Could not verify item availability"
              : "This item cannot be claimed"
          }
          description={itemError?.message ?? ITEM_UNAVAILABLE_MESSAGE}
          onRetry={hasValidItemId ? () => void loadContext() : undefined}
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/search" variant="primary" size="sm">
                Return to AI search
              </RouterLinkButton>
              <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
                View my claims
              </RouterLinkButton>
            </div>
          }
        />
      ) : (
        <div className={styles.twoColSplit}>
          {/* Left: Live Matched Catalog Item Summary */}
          <aside className={styles.stackMd} aria-label="Selected recovered item">
            <section className={styles.archivalPanel}>
              <div className={styles.evidenceHeader}>
                <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                  {itemRef}
                </span>
                <StatusBadge label="Listed for claim" tone="success" icon="check-circle" />
              </div>

              <h2 className={["type-title-lg", styles.wrapText].join(" ")}>{categoryLabel}</h2>

              {itemDetail.previews.length > 0 ? (
                <ImagePreview
                  src={itemDetail.previews[0]}
                  alt={`Public preview of ${categoryLabel} (${itemRef})`}
                  aspectRatio="4/3"
                  caption="Sanitized public archive preview"
                />
              ) : (
                <ImagePreview
                  src={null}
                  alt="Public preview withheld by archive policy"
                  aspectRatio="4/3"
                  fallbackLabel="Public photo withheld for verification privacy"
                />
              )}

              {itemDetail.descriptionEn && (
                <p className={["type-body-md", styles.wrapText].join(" ")}>
                  {itemDetail.descriptionEn}
                </p>
              )}
              {itemDetail.descriptionMl && (
                <p
                  lang="ml"
                  className={["type-body-sm", styles.wrapText].join(" ")}
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {itemDetail.descriptionMl}
                </p>
              )}

              <dl className={styles.metaGrid}>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">Approximate zone</dt>
                  <dd className="type-body-sm">{itemDetail.location.label}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">Verification step</dt>
                  <dd className="type-body-sm">Independent staff review required</dd>
                </div>
              </dl>

              <div className={styles.privacyNote}>
                <Icon name="lock" size={16} />
                <span className="type-body-sm">
                  Everything you submit on this page stays private to your account and assigned custody staff.
                </span>
              </div>
            </section>
          </aside>

          {/* Right: Ownership Evidence & Confirmation Form */}
          <section className={styles.archivalPanel} aria-labelledby="claim-form-heading">
            <h2 id="claim-form-heading" className="type-headline-md">
              Distinguishing evidence
            </h2>

            {existingActiveClaim && !createdClaim && (
              <Alert
                tone="warning"
                title="Active claim already recorded"
                actions={
                  <RouterLinkButton to={`/owner/claims/${existingActiveClaim.publicId}`} variant="secondary" size="sm">
                    Open {shortRef("CLM", existingActiveClaim.publicId)}
                  </RouterLinkButton>
                }
              >
                <span>
                  You already have a {claimStatusLabel(existingActiveClaim.status).label.toLowerCase()} claim on {itemRef}. Submitting a duplicate active claim is blocked by the archive.
                </span>
              </Alert>
            )}

            {evidenceFailedAfterCreate && createdClaim && (
              <Alert
                tone="warning"
                title={`Claim ${shortRef("CLM", createdClaim.publicId)} created — evidence retry needed`}
                actions={
                  <div className={styles.actionGroup}>
                    <Button
                      variant="primary"
                      size="sm"
                      busy={submitting}
                      loadingText="Uploading evidence..."
                      onClick={() => void handleRetryEvidenceOnly()}
                    >
                      Retry evidence upload
                    </Button>
                    <RouterLinkButton to={`/owner/claims/${createdClaim.publicId}`} variant="secondary" size="sm">
                      Open claim workspace
                    </RouterLinkButton>
                  </div>
                }
              >
                <span>
                  Your ownership claim has already been registered safely. Retry uploading your distinguishing statement or photo below without creating a duplicate claim.
                </span>
              </Alert>
            )}

            {submitError && !evidenceFailedAfterCreate && (
              <Alert tone="error" title="Claim submission could not be completed">
                <span>{submitError}</span>
              </Alert>
            )}

            {reportsError && (
              <Alert tone="info" title="Lost report list unavailable">
                <span>{reportsError}</span>
              </Alert>
            )}

            <form onSubmit={handleOpenConfirmation} className={styles.stackMd} noValidate>
              <Select
                label="Link an existing lost report"
                optionalText="Optional"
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
                  { value: "", label: "No linked report (evidence only)" },
                  ...reportOptions,
                ]}
                error={formErrors.lost_report}
                disabled={submitting || Boolean(createdClaim)}
                hint={
                  eligibleReports.length === 0
                    ? "No active unredacted lost reports found on your account; you can still submit a claim directly."
                    : "Only unredacted reports from your account are listed."
                }
              />

              <Textarea
                label="Distinguishing ownership details"
                placeholder="Describe non-public markings, serial numbers, keychains, inside contents, dents, or Malayalam/Manglish clues..."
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
                hint="Include details that are not visible in public search previews (English, Malayalam, or Manglish)."
              />

              <ImageUpload
                label="Private supporting photograph"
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
                hint="Optional: receipt, matching charger/box, earlier photo showing unique marks (JPEG or PNG up to 8 MiB)."
                privacyNotice="Uploaded over an encrypted same-origin request and stored privately for assigned custody staff only."
              />

              <FieldError message={formErrors.found_item} />

              <div className={styles.tintedPanel}>
                <span className="type-label-sm">What happens after submission</span>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Your claim enters the custody queue as <strong>Submitted</strong>. Staff compare your private evidence against internal item records and may request clarification before approving or declining.
                </p>
              </div>

              <div className={styles.actionGroup}>
                {createdClaim ? (
                  <Button
                    type="button"
                    variant="primary"
                    busy={submitting}
                    loadingText="Retrying evidence..."
                    onClick={() => void handleRetryEvidenceOnly()}
                  >
                    Retry uploading evidence for {shortRef("CLM", createdClaim.publicId)}
                  </Button>
                ) : (
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={submitting || Boolean(existingActiveClaim)}
                    leftIcon={<Icon name="shield-check" size={18} />}
                  >
                    Review &amp; submit claim
                  </Button>
                )}
                <Link to={`/search/match/${itemDetail.publicId}`} className={styles.inlineLink}>
                  Return to match details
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
        title="Confirm ownership claim submission"
        description={`You are submitting a private ownership claim for ${itemRef} (${categoryLabel || "Listed item"}).`}
        confirmLabel="Submit ownership claim"
        busy={submitting}
      >
        <div className={styles.stackSm}>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>Linked report:</strong>{" "}
            {selectedReportId ? formatReportSummary(selectedReportId, eligibleReports, categories) : "None"}
          </p>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>Written evidence:</strong>{" "}
            {statement.trim() ? `${[...statement.trim()].length} characters prepared` : "No text statement"}
          </p>
          <p className="type-body-sm" style={{ margin: 0 }}>
            <strong>Supporting photo:</strong>{" "}
            {attachmentFile ? `${attachmentFile.name} (private upload)` : "None attached"}
          </p>
          <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
            Submitting creates an official claim record for human verification; it does not immediately reserve or grant the item.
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
): string {
  const found = reports.find((r) => r.publicId === reportId);
  if (!found) return shortRef("RPT", reportId);
  return `${shortRef("RPT", found.publicId)} · ${formatCategoryLabel(found.category, categories)}`;
}
