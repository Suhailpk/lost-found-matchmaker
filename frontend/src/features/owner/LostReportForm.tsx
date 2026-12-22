import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  OwnerApiError,
  deleteLostReportImage,
  saveOrSubmitLostReport,
  type CategoryItem,
  type LostLocationOption,
  type LostReport,
  type LostReportImage,
  type LostReportLocationLink,
} from "../../api/ownerReportsApi";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  ConfirmationDialog,
  FieldError,
  Icon,
  ImagePreview,
  ImageUpload,
  Input,
  PhotoGrid,
  Select,
  StatusBadge,
  Textarea,
} from "../../components";
import { IMAGE_QUERY_CONSTRAINTS } from "../../tokens/designTokens";
import styles from "./owner.module.css";
import {
  MAX_DESCRIPTION_CHARS,
  MAX_LOCATION_HINT_CHARS,
  checkImageDimensions,
  localTodayIso,
  shortRef,
  validateLostReportForm,
} from "./reportPresentation";

export interface LostReportFormProps {
  mode: "create" | "edit";
  categories: readonly CategoryItem[];
  locations: readonly LostLocationOption[];
  initialReport?: LostReport | null;
  initialImages?: readonly LostReportImage[];
  cancelTo: string;
  onCancel?: () => void;
  onSuccess: (report: LostReport, images: LostReportImage[]) => void;
}

export function LostReportForm({
  mode,
  categories,
  locations,
  initialReport = null,
  initialImages = [],
  cancelTo,
  onCancel,
  onSuccess,
}: LostReportFormProps) {
  const [savedReport, setSavedReport] = useState<LostReport | null>(initialReport);
  const [uploadedImages, setUploadedImages] = useState<LostReportImage[]>([...initialImages]);
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [stagedUpload, setStagedUpload] = useState<File | null>(null);

  const [category, setCategory] = useState(initialReport?.category ?? "");
  const [descriptionEn, setDescriptionEn] = useState(initialReport?.descriptionEn ?? "");
  const [descriptionMl, setDescriptionMl] = useState(initialReport?.descriptionMl ?? "");
  const [lostFrom, setLostFrom] = useState(initialReport?.lostFrom ?? "");
  const [lostUntil, setLostUntil] = useState(initialReport?.lostUntil ?? "");
  const [selectedLocations, setSelectedLocations] = useState<Map<string, string>>(() => {
    const map = new Map<string, string>();
    for (const loc of initialReport?.locations ?? []) {
      map.set(loc.publicId, loc.locationHint);
    }
    return map;
  });

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [recoveryNotice, setRecoveryNotice] = useState<string | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);

  const [busyAction, setBusyAction] = useState<"draft" | "open" | "save" | null>(null);
  const [deletingImage, setDeletingImage] = useState<LostReportImage | null>(null);
  const [deletingBusy, setDeletingBusy] = useState(false);

  const workingRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const isAlreadyOpen = savedReport?.status === "open";
  const todayIso = localTodayIso();

  function buildDesiredLocations(): LostReportLocationLink[] {
    return Array.from(selectedLocations.entries()).map(([publicId, locationHint]) => ({
      publicId,
      locationHint: locationHint.trim(),
    }));
  }

  function toggleLocation(locationId: string, checked: boolean) {
    if (!checked && isAlreadyOpen && selectedLocations.size <= 1 && selectedLocations.has(locationId)) {
      setFieldErrors((errs) => ({
        ...errs,
        locations: "An open lost report must keep at least one eligible location.",
      }));
      return;
    }

    setSelectedLocations((prev) => {
      const next = new Map(prev);
      if (checked) {
        if (!next.has(locationId)) next.set(locationId, "");
      } else {
        next.delete(locationId);
      }
      return next;
    });

    setFieldErrors((prev) => {
      if (!prev.locations) return prev;
      const copy = { ...prev };
      delete copy.locations;
      return copy;
    });
  }

  function updateLocationHint(locationId: string, hint: string) {
    setSelectedLocations((prev) => {
      if (!prev.has(locationId)) return prev;
      const next = new Map(prev);
      next.set(locationId, hint);
      return next;
    });
  }

  async function handleAddPendingFile(file: File | null) {
    setStagedUpload(null);
    setPhotoError(null);
    if (!file) return;

    const dimensionIssue = await checkImageDimensions(file);
    if (dimensionIssue) {
      setPhotoError(dimensionIssue);
      return;
    }

    setPendingFiles((prev) => [...prev, file]);
  }

  function removePendingFile(index: number) {
    setPendingFiles((prev) => prev.filter((_, idx) => idx !== index));
  }

  async function handleConfirmDeleteImage() {
    if (!deletingImage || !savedReport || deletingBusy) return;
    setDeletingBusy(true);
    setPhotoError(null);
    const controller = new AbortController();
    try {
      await deleteLostReportImage(savedReport.publicId, deletingImage.publicId, controller.signal);
      setUploadedImages((prev) => prev.filter((img) => img.publicId !== deletingImage.publicId));
      setDeletingImage(null);
    } catch (error) {
      if (error instanceof OwnerApiError) {
        setPhotoError(error.message);
      } else {
        setPhotoError("The photograph could not be removed. Please try again.");
      }
    } finally {
      setDeletingBusy(false);
    }
  }

  async function executeSave(targetIntent: "draft" | "open", buttonTag: "draft" | "open" | "save") {
    if (workingRef.current) return;
    setSubmitError(null);
    setRecoveryNotice(null);

    const desiredLocations = buildDesiredLocations();
    const validation = validateLostReportForm(
      {
        category,
        descriptionEn,
        descriptionMl,
        lostFrom,
        lostUntil,
        desiredLocations,
        targetIntent,
      },
      todayIso,
    );

    if (Object.keys(validation).length > 0) {
      setFieldErrors(validation);
      setSubmitError("Review the highlighted fields before saving this report.");
      return;
    }

    setFieldErrors({});
    workingRef.current = true;
    setBusyAction(buttonTag);
    const controller = new AbortController();
    abortRef.current = controller;

    let latestReport = savedReport;
    let latestImages = [...uploadedImages];

    try {
      const result = await saveOrSubmitLostReport({
        existingReport: savedReport,
        targetIntent,
        fields: {
          category,
          descriptionEn: descriptionEn.trim(),
          descriptionMl: descriptionMl.trim(),
          lostFrom: lostFrom || null,
          lostUntil: lostUntil || null,
        },
        desiredLocations,
        pendingFiles: [...pendingFiles],
        signal: controller.signal,
        callbacks: {
          onReportSaved: (report) => {
            latestReport = report;
            setSavedReport(report);
          },
          onImageUploaded: (image, uploadedFile) => {
            latestImages = [...latestImages, image];
            setUploadedImages((prev) => [...prev, image]);
            setPendingFiles((prev) => prev.filter((item) => item !== uploadedFile));
          },
        },
      });
      if (!controller.signal.aborted) {
        onSuccess(result, latestImages);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof OwnerApiError) {
        setFieldErrors(error.fields);
        setSubmitError(error.message);
      } else {
        setSubmitError("Unable to complete report submission right now. Try again shortly.");
      }
      if (latestReport && !initialReport) {
        setRecoveryNotice(
          `Your draft ${shortRef("RPT", latestReport.publicId)} is already saved on the server. Fix the issue below and retry without creating a duplicate report.`,
        );
      }
    } finally {
      workingRef.current = false;
      setBusyAction(null);
    }
  }

  function handleFormSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void executeSave(
      "open",
      isAlreadyOpen || mode === "edit" ? (isAlreadyOpen ? "save" : "open") : "open",
    );
  }

  const primarySubmitLabel = isAlreadyOpen
    ? "Save changes"
    : savedReport && mode === "create"
      ? "Retry & open report"
      : "Submit lost-item report";

  const activeReference = savedReport ? shortRef("RPT", savedReport.publicId) : null;

  return (
    <div className={styles.formTwoCol}>
      <form className={styles.formPanel} onSubmit={handleFormSubmit} noValidate>
        {recoveryNotice && (
          <Alert tone="warning" title="Draft saved — finish remaining steps">
            {recoveryNotice}
          </Alert>
        )}

        {submitError && (
          <Alert tone="error" title="Could not complete report">
            {submitError}
          </Alert>
        )}

        {activeReference && (
          <div className={styles.reportMetaRow}>
            <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
              {activeReference}
            </span>
            <StatusBadge
              label={isAlreadyOpen ? "Open • Active" : "Draft saved"}
              tone={isAlreadyOpen ? "info" : "neutral"}
            />
          </div>
        )}

        {/* Group 1: What was lost */}
        <fieldset className={styles.fieldset} disabled={busyAction !== null}>
          <legend className={styles.legend}>1. What was lost</legend>

          {categories.length === 0 ? (
            <Alert tone="warning" title="No active categories available">
              An active item category is required even to save a draft report. Configure active categories before creating a report.
            </Alert>
          ) : (
            <Select
              label="Category"
              required
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="Select a category"
              error={fieldErrors.category}
              options={categories.map((cat) => ({
                value: cat.publicId,
                label: cat.nameMl ? `${cat.nameEn} (${cat.nameMl})` : cat.nameEn,
              }))}
            />
          )}

          {fieldErrors.description && <FieldError message={fieldErrors.description} />}

          <Textarea
            label="Description (English)"
            optionalText={descriptionMl.trim() ? "Optional if Malayalam filled" : "English or Malayalam required"}
            value={descriptionEn}
            onChange={(e) => setDescriptionEn(e.target.value)}
            placeholder="Color, brand, material, size, model markings, or visible wear."
            rows={3}
            showCount
            softMaxLength={MAX_DESCRIPTION_CHARS}
            error={fieldErrors.description_en}
          />

          <Textarea
            label="Description (Malayalam / Manglish)"
            optionalText="Optional"
            lang="ml"
            value={descriptionMl}
            onChange={(e) => setDescriptionMl(e.target.value)}
            placeholder="ഉദാ: കറുത്ത ചെറിയ ബാഗ്, അല്ലെങ്കിൽ karutha leather wallet"
            hint="Malayalam Unicode and Manglish text are preserved intact without auto-translation."
            rows={3}
            showCount
            softMaxLength={MAX_DESCRIPTION_CHARS}
            error={fieldErrors.description_ml}
          />
        </fieldset>

        {/* Group 2: Where and when */}
        <fieldset className={styles.fieldset} disabled={busyAction !== null}>
          <legend className={styles.legend}>2. Where and when</legend>

          <div className={styles.sectionBlock}>
            <span className="type-label-lg">
              Eligible custody locations {isAlreadyOpen ? "*" : "(required to open report)"}
            </span>
            <p className="type-body-sm muted">
              Choose every participating location where you may have misplaced the belonging. You may include a private landmark hint per location (max 240 characters).
            </p>

            {locations.length === 0 ? (
              <Alert tone="info" title="No participating public locations active">
                You can save this report as a draft now, then open it for search once an organization custody location becomes active.
              </Alert>
            ) : (
              <div className={styles.locationList}>
                {locations.map((loc) => {
                  const isChecked = selectedLocations.has(loc.publicId);
                  const hintVal = selectedLocations.get(loc.publicId) ?? "";
                  return (
                    <div
                      key={loc.publicId}
                      className={[
                        styles.locationCard,
                        isChecked ? styles.locationCardSelected : "",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                    >
                      <Checkbox
                        label={loc.label}
                        description={loc.organization}
                        checked={isChecked}
                        onChange={(e) => toggleLocation(loc.publicId, e.target.checked)}
                      />
                      {isChecked && (
                        <div className={styles.hintIndent}>
                          <Input
                            label={`Specific place hint for ${loc.label}`}
                            optionalText="Optional"
                            value={hintVal}
                            maxLength={MAX_LOCATION_HINT_CHARS}
                            onChange={(e) => updateLocationHint(loc.publicId, e.target.value)}
                            placeholder="e.g. Second-floor reading table near East staircase"
                            hint="Up to 240 characters; kept private to you."
                            error={fieldErrors.location_hint}
                          />
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
            <FieldError message={fieldErrors.locations ?? fieldErrors.location} />
          </div>

          <div className={styles.fieldGrid2}>
            <Input
              type="date"
              label="Earliest date lost"
              optionalText="Optional"
              value={lostFrom}
              max={todayIso}
              onChange={(e) => setLostFrom(e.target.value)}
              error={fieldErrors.lost_from}
            />
            <Input
              type="date"
              label="Latest date lost"
              optionalText="Optional"
              value={lostUntil}
              max={todayIso}
              onChange={(e) => setLostUntil(e.target.value)}
              error={fieldErrors.lost_until}
            />
          </div>
        </fieldset>

        {/* Group 3: Private Reference Photographs */}
        <fieldset className={styles.fieldset} disabled={busyAction !== null}>
          <legend className={styles.legend}>3. Reference photographs (optional)</legend>

          {uploadedImages.length > 0 && (
            <div className={styles.sectionBlock}>
              <span className="type-label-lg">Saved reference photographs</span>
              <PhotoGrid
                items={uploadedImages.map((img, idx) => ({
                  id: img.publicId,
                  src: img.originalUrl,
                  alt: `Saved reference photograph ${idx + 1}`,
                  caption: `Photo #${img.position + 1} • Private`,
                  badge: <StatusBadge label="Private" tone="neutral" icon="lock" />,
                  action: (
                    <Button
                      variant="quiet"
                      size="sm"
                      leftIcon={<Icon name="trash" size={16} />}
                      onClick={() => setDeletingImage(img)}
                    >
                      Remove
                    </Button>
                  ),
                }))}
              />
            </div>
          )}

          {pendingFiles.length > 0 && (
            <div className={styles.sectionBlock}>
              <span className="type-label-lg">
                Photographs queued to upload ({pendingFiles.length})
              </span>
              <div className={styles.pendingFileList}>
                {pendingFiles.map((file, idx) => (
                  <div key={`${file.name}-${file.size}-${idx}`} className={styles.pendingFileCard}>
                    <ImagePreview
                      file={file}
                      alt={`Queued preview: ${file.name}`}
                      aspectRatio="4/3"
                      recognitionFrame
                    />
                    <div className={styles.pendingFileFooter}>
                      <span className="type-body-sm muted" style={{ overflowWrap: "anywhere" }}>
                        {file.name}
                      </span>
                      <Button
                        variant="quiet"
                        size="sm"
                        leftIcon={<Icon name="trash" size={16} />}
                        onClick={() => removePendingFile(idx)}
                      >
                        Remove
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <ImageUpload
            label="Add a private reference photograph"
            value={stagedUpload}
            onChange={(file) => void handleAddPendingFile(file)}
            onValidationError={(err) => setPhotoError(err?.message ?? null)}
            acceptedMimeTypes={IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes}
            maxBytes={IMAGE_QUERY_CONSTRAINTS.maxBytes}
            error={photoError ?? fieldErrors.source}
            hint="Single-frame JPEG or PNG up to 8 MiB (max 6000 px side, 12 MP). Stored privately for your report only."
            privacyNotice="Accessible only in your authenticated owner session — never shown publicly."
            disabled={busyAction !== null}
          />
        </fieldset>

        <div className={styles.formFooter}>
          {onCancel ? (
            <Button type="button" variant="quiet" onClick={onCancel} disabled={busyAction !== null}>
              Cancel
            </Button>
          ) : (
            <Link to={cancelTo} className={styles.textLink}>
              Cancel
            </Link>
          )}

          <div className={styles.reportActions}>
            {!isAlreadyOpen && (
              <Button
                type="button"
                variant="secondary"
                busy={busyAction === "draft"}
                loadingText="Saving draft…"
                disabled={busyAction !== null || categories.length === 0}
                onClick={() => void executeSave("draft", "draft")}
              >
                {savedReport ? "Update draft" : "Save as draft"}
              </Button>
            )}

            <Button
              type="submit"
              variant="primary"
              busy={busyAction === "open" || busyAction === "save"}
              loadingText={isAlreadyOpen ? "Saving changes…" : "Submitting report…"}
              disabled={
                busyAction !== null ||
                categories.length === 0 ||
                (!isAlreadyOpen && locations.length === 0)
              }
              rightIcon={<Icon name="check" size={16} />}
            >
              {primarySubmitLabel}
            </Button>
          </div>
        </div>
      </form>

      <aside className={styles.sidebarStack} aria-label="Reporting guidance">
        <Card>
          <div className={styles.sectionBlock}>
            <div className={styles.guidanceRow}>
              <Icon name="shield-check" size={20} />
              <h2 className="type-title-md">Privacy &amp; verification</h2>
            </div>
            <p className="type-body-sm muted">
              Your lost-item report and reference photographs remain private to your account. Only authorized archive staff verify ownership claims before any recovered item is released.
            </p>
          </div>
        </Card>

        <Card variant="low">
          <div className={styles.sectionBlock}>
            <h2 className="type-title-md">Already searched?</h2>
            <p className="type-body-sm muted">
              New found belongings are cataloged continuously. Filing an open report keeps your structured description ready to reuse during archive matching.
            </p>
            <Link to="/search" className={styles.textLink}>
              Open AI archive search →
            </Link>
          </div>
        </Card>
      </aside>

      <ConfirmationDialog
        open={Boolean(deletingImage)}
        onClose={() => setDeletingImage(null)}
        onConfirm={() => void handleConfirmDeleteImage()}
        title="Remove reference photograph?"
        description="This private photograph will be marked for deletion and removed from your report immediately."
        confirmLabel="Remove photograph"
        tone="destructive"
        busy={deletingBusy}
      />
    </div>
  );
}
