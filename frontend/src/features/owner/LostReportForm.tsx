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
import { useI18n } from "../../i18n";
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
  const { locale, t, formatNumber } = useI18n();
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
        locations: t("reports.form.keepOneLocErr"),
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

    const dimensionIssue = await checkImageDimensions(file, t);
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
        setPhotoError(t("reports.form.removePhotoErr"));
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
      t,
    );

    if (Object.keys(validation).length > 0) {
      setFieldErrors(validation);
      setSubmitError(t("reports.form.reviewFieldsErr"));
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
        setSubmitError(t("reports.form.submitFailedErr"));
      }
      if (latestReport && !initialReport) {
        setRecoveryNotice(
          t("reports.form.recoveryDraft", { ref: shortRef("RPT", latestReport.publicId) }),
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
    ? t("reports.form.saveChanges")
    : savedReport && mode === "create"
      ? t("reports.form.retryAndOpen")
      : t("reports.form.submitReport");

  const activeReference = savedReport ? shortRef("RPT", savedReport.publicId) : null;

  return (
    <div className={styles.formTwoCol}>
      <form className={styles.formPanel} onSubmit={handleFormSubmit} noValidate>
        {recoveryNotice && (
          <Alert tone="warning" title={t("reports.form.recoveryTitle")}>
            {recoveryNotice}
          </Alert>
        )}

        {submitError && (
          <Alert tone="error" title={t("reports.form.submitErrorTitle")}>
            {submitError}
          </Alert>
        )}

        {activeReference && (
          <div className={styles.reportMetaRow}>
            <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
              {activeReference}
            </span>
            <StatusBadge
              label={isAlreadyOpen ? t("status.report.open") : t("reports.form.draftSavedBadge")}
              tone={isAlreadyOpen ? "info" : "neutral"}
            />
          </div>
        )}

        {/* Group 1: What was lost */}
        <fieldset className={styles.fieldset} disabled={busyAction !== null}>
          <legend className={styles.legend}>{t("reports.form.legend1")}</legend>

          {categories.length === 0 ? (
            <Alert tone="warning" title={t("reports.form.noCategoriesTitle")}>
              {t("reports.form.noCategoriesBody")}
            </Alert>
          ) : (
            <Select
              label={t("reports.detail.categoryLabel")}
              required
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder={t("reports.form.selectCategory")}
              error={fieldErrors.category}
              options={categories.map((cat) => ({
                value: cat.publicId,
                label:
                  locale === "ml" && cat.nameMl
                    ? `${cat.nameMl} (${cat.nameEn})`
                    : cat.nameMl
                      ? `${cat.nameEn} (${cat.nameMl})`
                      : cat.nameEn,
              }))}
            />
          )}

          {fieldErrors.description && <FieldError message={fieldErrors.description} />}

          <Textarea
            label={t("reports.detail.descEnLabel")}
            optionalText={descriptionMl.trim() ? t("reports.form.optionalIfMl") : t("reports.form.enOrMlReq")}
            value={descriptionEn}
            onChange={(e) => setDescriptionEn(e.target.value)}
            placeholder={t("reports.form.enPlaceholder")}
            rows={3}
            showCount
            softMaxLength={MAX_DESCRIPTION_CHARS}
            error={fieldErrors.description_en}
          />

          <Textarea
            label={t("reports.detail.descMlLabel")}
            optionalText={t("auth.optionalText")}
            lang="ml"
            value={descriptionMl}
            onChange={(e) => setDescriptionMl(e.target.value)}
            placeholder={t("reports.form.mlPlaceholder")}
            hint={t("reports.form.mlPreserveHint")}
            rows={3}
            showCount
            softMaxLength={MAX_DESCRIPTION_CHARS}
            error={fieldErrors.description_ml}
          />
        </fieldset>

        {/* Group 2: Where and when */}
        <fieldset className={styles.fieldset} disabled={busyAction !== null}>
          <legend className={styles.legend}>{t("reports.form.legend2")}</legend>

          <div className={styles.sectionBlock}>
            <span className="type-label-lg">
              {isAlreadyOpen ? t("reports.form.eligibleLocsOpen") : t("reports.form.eligibleLocsReq")}
            </span>
            <p className="type-body-sm muted">
              {t("reports.form.eligibleLocsHelp")}
            </p>

            {locations.length === 0 ? (
              <Alert tone="info" title={t("reports.form.noActiveLocsTitle")}>
                {t("reports.form.noActiveLocsBody")}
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
                            label={t("reports.form.locHintLabel", { label: loc.label })}
                            optionalText={t("auth.optionalText")}
                            value={hintVal}
                            maxLength={MAX_LOCATION_HINT_CHARS}
                            onChange={(e) => updateLocationHint(loc.publicId, e.target.value)}
                            placeholder={t("reports.form.locHintPlaceholder")}
                            hint={t("reports.form.locHintPrivacy")}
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
              label={t("reports.form.earliestLost")}
              optionalText={t("auth.optionalText")}
              value={lostFrom}
              max={todayIso}
              onChange={(e) => setLostFrom(e.target.value)}
              error={fieldErrors.lost_from}
            />
            <Input
              type="date"
              label={t("reports.form.latestLost")}
              optionalText={t("auth.optionalText")}
              value={lostUntil}
              max={todayIso}
              onChange={(e) => setLostUntil(e.target.value)}
              error={fieldErrors.lost_until}
            />
          </div>
        </fieldset>

        {/* Group 3: Private Reference Photographs */}
        <fieldset className={styles.fieldset} disabled={busyAction !== null}>
          <legend className={styles.legend}>{t("reports.form.legend3")}</legend>

          {uploadedImages.length > 0 && (
            <div className={styles.sectionBlock}>
              <span className="type-label-lg">{t("reports.form.savedPhotos")}</span>
              <PhotoGrid
                items={uploadedImages.map((img, idx) => ({
                  id: img.publicId,
                  src: img.originalUrl,
                  alt: t("reports.form.savedPhotoAlt", { num: formatNumber(idx + 1) }),
                  caption: t("reports.detail.photoCaption", { num: formatNumber(img.position + 1) }),
                  badge: <StatusBadge label={t("reports.form.privateBadge")} tone="neutral" icon="lock" />,
                  action: (
                    <Button
                      variant="quiet"
                      size="sm"
                      leftIcon={<Icon name="trash" size={16} />}
                      onClick={() => setDeletingImage(img)}
                    >
                      {t("action.remove")}
                    </Button>
                  ),
                }))}
              />
            </div>
          )}

          {pendingFiles.length > 0 && (
            <div className={styles.sectionBlock}>
              <span className="type-label-lg">
                {t("reports.form.queuedCount", { count: formatNumber(pendingFiles.length) })}
              </span>
              <div className={styles.pendingFileList}>
                {pendingFiles.map((file, idx) => (
                  <div key={`${file.name}-${file.size}-${idx}`} className={styles.pendingFileCard}>
                    <ImagePreview
                      file={file}
                      alt={t("reports.form.queuedPreviewAlt", { name: file.name })}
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
                        {t("action.remove")}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <ImageUpload
            label={t("reports.form.addPhotoLabel")}
            value={stagedUpload}
            onChange={(file) => void handleAddPendingFile(file)}
            onValidationError={(err) => setPhotoError(err?.message ?? null)}
            acceptedMimeTypes={IMAGE_QUERY_CONSTRAINTS.acceptedMimeTypes}
            maxBytes={IMAGE_QUERY_CONSTRAINTS.maxBytes}
            error={photoError ?? fieldErrors.source}
            hint={t("reports.form.addPhotoHint")}
            privacyNotice={t("reports.form.addPhotoPrivacy")}
            disabled={busyAction !== null}
          />
        </fieldset>

        <div className={styles.formFooter}>
          {onCancel ? (
            <Button type="button" variant="quiet" onClick={onCancel} disabled={busyAction !== null}>
              {t("action.cancel")}
            </Button>
          ) : (
            <Link to={cancelTo} className={styles.textLink}>
              {t("action.cancel")}
            </Link>
          )}

          <div className={styles.reportActions}>
            {!isAlreadyOpen && (
              <Button
                type="button"
                variant="secondary"
                busy={busyAction === "draft"}
                loadingText={t("reports.form.savingDraft")}
                disabled={busyAction !== null || categories.length === 0}
                onClick={() => void executeSave("draft", "draft")}
              >
                {savedReport ? t("reports.form.updateDraft") : t("reports.form.saveAsDraft")}
              </Button>
            )}

            <Button
              type="submit"
              variant="primary"
              busy={busyAction === "open" || busyAction === "save"}
              loadingText={isAlreadyOpen ? t("reports.form.savingChanges") : t("reports.form.submittingReport")}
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

      <aside className={styles.sidebarStack} aria-label={t("reports.form.guidanceAria")}>
        <Card>
          <div className={styles.sectionBlock}>
            <div className={styles.guidanceRow}>
              <Icon name="shield-check" size={20} />
              <h2 className="type-title-md">{t("reports.form.privacyHeading")}</h2>
            </div>
            <p className="type-body-sm muted">
              {t("reports.form.privacyBody")}
            </p>
          </div>
        </Card>

        <Card variant="low">
          <div className={styles.sectionBlock}>
            <h2 className="type-title-md">{t("reports.form.alreadySearchedTitle")}</h2>
            <p className="type-body-sm muted">
              {t("reports.form.alreadySearchedBody")}
            </p>
            <Link to="/search" className={styles.textLink}>
              {t("reports.form.openAiSearch")}
            </Link>
          </div>
        </Card>
      </aside>

      <ConfirmationDialog
        open={Boolean(deletingImage)}
        onClose={() => setDeletingImage(null)}
        onConfirm={() => void handleConfirmDeleteImage()}
        title={t("reports.detail.confirmRemovePhotoTitle")}
        description={t("reports.detail.confirmRemovePhotoDesc")}
        confirmLabel={t("reports.detail.confirmRemovePhotoCta")}
        tone="destructive"
        busy={deletingBusy}
      />
    </div>
  );
}
