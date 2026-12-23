import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { isValidUuid } from "../auth/sessionContract";
import {
  OwnerApiError,
  deleteLostReportImage,
  getLostReport,
  listCategories,
  listLostLocations,
  listLostReportImages,
  transitionLostReportState,
  type CategoryItem,
  type LostLocationOption,
  type LostReport,
  type LostReportImage,
  type LostReportTransitionAction,
} from "../api/ownerReportsApi";
import {
  Alert,
  Button,
  Card,
  ConfirmationDialog,
  ErrorState,
  Icon,
  PhotoGrid,
  Skeleton,
  StatusBadge,
} from "../components";
import { LostReportForm } from "../features/owner/LostReportForm";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/owner/owner.module.css";
import { shortRef } from "../features/owner/reportPresentation";
import {
  localizedCategoryById,
  localizedDateRange,
  localizedLocationById,
  localizedReportHeading,
  localizedReportStatusBadge,
  useI18n,
} from "../i18n";

export function OwnerReportDetailPage() {
  const { locale, t, translateDynamicKey, formatShortDate, formatNumber } = useI18n();
  const { reportId } = useParams<{ reportId: string }>();

  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  const [report, setReport] = useState<LostReport | null>(null);
  const [images, setImages] = useState<LostReportImage[]>([]);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);

  const [editing, setEditing] = useState(false);
  const [confirmAction, setConfirmAction] = useState<LostReportTransitionAction | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [deletingImage, setDeletingImage] = useState<LostReportImage | null>(null);
  const [deletingImageBusy, setDeletingImageBusy] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const tRef = useRef(t);
  tRef.current = t;

  const loadDetail = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    if (!isValidUuid(reportId)) {
      setLoading(false);
      setNotFound(true);
      setReport(null);
      return;
    }

    setLoading(true);
    setNotFound(false);
    setLoadError(null);

    try {
      const [rpt, imgs, cats, locs] = await Promise.all([
        getLostReport(reportId, controller.signal),
        listLostReportImages(reportId, controller.signal).catch(() => [] as LostReportImage[]),
        listCategories(controller.signal).catch(() => [] as CategoryItem[]),
        listLostLocations(controller.signal).catch(() => [] as LostLocationOption[]),
      ]);
      if (controller.signal.aborted) return;
      setReport(rpt);
      setImages(imgs);
      setCategories(cats);
      setLocations(locs);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError && err.status === 404) {
        setNotFound(true);
      } else {
        setLoadError(
          err instanceof OwnerApiError
            ? err.message
            : tRef.current("reports.detail.unableLoadErr"),
        );
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [reportId]);

  useEffect(() => {
    setEditing(false);
    setActionError(null);
    setActionSuccess(null);
    void loadDetail();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadDetail]);

  async function runTransition(action: LostReportTransitionAction) {
    if (!report || actionBusy) return;
    setActionBusy(true);
    setActionError(null);
    setActionSuccess(null);
    const controller = new AbortController();
    try {
      const updated = await transitionLostReportState(report.publicId, action, controller.signal);
      setReport(updated);
      setConfirmAction(null);
      setActionSuccess(
        action === "open"
          ? t("reports.detail.openedSuccess")
          : action === "resolve"
            ? t("reports.detail.resolvedSuccess")
            : t("reports.detail.withdrawnSuccess"),
      );
    } catch (err) {
      setConfirmAction(null);
      setActionError(
        err instanceof OwnerApiError
          ? err.message
          : t("reports.detail.unableStatusUpdate"),
      );
    } finally {
      setActionBusy(false);
    }
  }

  async function handleDeleteImage() {
    if (!report || !deletingImage || deletingImageBusy) return;
    setDeletingImageBusy(true);
    setActionError(null);
    const controller = new AbortController();
    try {
      await deleteLostReportImage(report.publicId, deletingImage.publicId, controller.signal);
      setImages((prev) => prev.filter((img) => img.publicId !== deletingImage.publicId));
      setDeletingImage(null);
      setActionSuccess(t("reports.detail.photoRemovedSuccess"));
    } catch (err) {
      setDeletingImage(null);
      setActionError(
        err instanceof OwnerApiError
          ? err.message
          : t("reports.detail.unableDeletePhoto"),
      );
    } finally {
      setDeletingImageBusy(false);
    }
  }

  if (loading) {
    return (
      <div className={styles.pageCompact} aria-label={t("reports.detail.loadingAria")}>
        <Skeleton variant="short-text" count={1} label={t("reports.detail.loadingHeader")} />
        <Skeleton variant="card" count={2} label={t("reports.detail.loadingAria")} />
      </div>
    );
  }

  if (notFound || !report) {
    return (
      <ErrorState
        eyebrow={t("reports.detail.notFoundEyebrow")}
        title={t("reports.detail.notFoundTitle")}
        description={t("reports.detail.notFoundDesc")}
        actions={
          <RouterLinkButton to="/owner/reports" variant="primary">
            {t("reports.new.back")}
          </RouterLinkButton>
        }
      />
    );
  }

  if (loadError) {
    return (
      <ErrorState
        eyebrow={t("reports.detail.unavailableEyebrow")}
        title={t("reports.detail.unavailableTitle")}
        description={loadError}
        onRetry={() => void loadDetail()}
      />
    );
  }

  const isEditable = report.status === "draft" || report.status === "open";
  const badge = localizedReportStatusBadge(report.status, translateDynamicKey);
  const heading = localizedReportHeading(report, categories, locale, t);

  const activeLocationIds = new Set(locations.map((l) => l.publicId));
  const hasEligibleLocation = report.locations.some((l) => activeLocationIds.has(l.publicId));

  return (
    <div className={styles.pageCompact}>
      <div className={styles.topBar}>
        <div className={styles.topBarCopy}>
          <Link to="/owner/reports" className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>{t("reports.new.back")}</span>
          </Link>
          <div className={styles.reportMetaRow}>
            <span className="type-mono-md" style={{ color: "var(--color-primary)" }}>
              {shortRef("RPT", report.publicId)}
            </span>
            <StatusBadge label={badge.label} tone={badge.tone} />
          </div>
          <h1 className={["type-headline-lg", styles.wrapText].join(" ")}>{heading}</h1>
        </div>

        {!editing && (
          <div className={styles.reportActions}>
            {isEditable && (
              <Button variant="secondary" onClick={() => setEditing(true)}>
                {t("reports.detail.editDetails")}
              </Button>
            )}
            {report.status === "draft" && (
              <Button
                variant="primary"
                busy={actionBusy && confirmAction === null}
                disabled={actionBusy}
                onClick={() => void runTransition("open")}
              >
                {t("reports.detail.openReport")}
              </Button>
            )}
            {report.status === "open" && (
              <Button
                variant="primary"
                disabled={actionBusy}
                onClick={() => setConfirmAction("resolve")}
              >
                {t("reports.detail.markResolved")}
              </Button>
            )}
            {isEditable && (
              <Button
                variant="destructive"
                disabled={actionBusy}
                onClick={() => setConfirmAction("withdraw")}
              >
                {t("reports.detail.withdrawReport")}
              </Button>
            )}
          </div>
        )}
      </div>

      {actionSuccess && (
        <Alert tone="success">{actionSuccess}</Alert>
      )}
      {actionError && (
        <Alert tone="error" title={t("reports.detail.actionFailed")}>
          {actionError}
        </Alert>
      )}

      {report.status === "draft" && !hasEligibleLocation && !editing && (
        <Alert tone="info" title={t("reports.detail.draftNeedsLocTitle")}>
          {t("reports.detail.draftNeedsLocDesc")}
        </Alert>
      )}

      {editing && isEditable ? (
        <LostReportForm
          mode="edit"
          categories={categories}
          locations={locations}
          initialReport={report}
          initialImages={images}
          cancelTo={`/owner/reports/${report.publicId}`}
          onCancel={() => setEditing(false)}
          onSuccess={(updatedReport, updatedImages) => {
            setReport(updatedReport);
            setImages(updatedImages);
            setEditing(false);
            setActionSuccess(t("reports.detail.savedSuccess"));
          }}
        />
      ) : (
        <div className={styles.twoCol}>
          {/* Left Column: Private Photos & Metadata */}
          <section className={styles.sectionBlock} aria-label={t("reports.detail.infoAria")}>
            <Card
              header={
                <div className={styles.reportMetaRow} style={{ justifyContent: "space-between" }}>
                  <h2 className="type-title-lg">{t("reports.detail.privatePhotosHeading")}</h2>
                  <StatusBadge label={t("reports.detail.ownerOnlyBadge")} tone="neutral" icon="lock" />
                </div>
              }
            >
              <PhotoGrid
                items={images.map((img, idx) => ({
                  id: img.publicId,
                  src: img.originalUrl,
                  alt: t("reports.detail.photoAlt", { num: formatNumber(idx + 1), heading }),
                  caption: t("reports.detail.photoCaption", { num: formatNumber(img.position + 1) }),
                  action: isEditable ? (
                    <Button
                      variant="quiet"
                      size="sm"
                      leftIcon={<Icon name="trash" size={16} />}
                      onClick={() => setDeletingImage(img)}
                    >
                      {t("action.remove")}
                    </Button>
                  ) : undefined,
                }))}
                emptyMessage={
                  isEditable
                    ? t("reports.detail.noPhotosEditable")
                    : t("reports.detail.noPhotosReadonly")
                }
              />
            </Card>

            <Card>
              <div className={styles.sectionBlock}>
                <h2 className="type-title-lg">{t("reports.detail.reportedDetailsHeading")}</h2>

                <dl className={styles.detailList}>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>{t("reports.detail.categoryLabel")}</dt>
                    <dd className={styles.detailValue}>
                      {localizedCategoryById(report.category, categories, locale, t)}
                    </dd>
                  </div>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>{t("reports.detail.approxDateLost")}</dt>
                    <dd className={styles.detailValue}>
                      {localizedDateRange(report.lostFrom, report.lostUntil, locale, t)}
                    </dd>
                  </div>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>{t("reports.detail.reportRefLabel")}</dt>
                    <dd className="type-mono-sm" style={{ margin: 0 }}>
                      {report.publicId}
                    </dd>
                  </div>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>{t("reports.detail.loggedDateLabel")}</dt>
                    <dd className={styles.detailValue}>{formatShortDate(report.createdAt)}</dd>
                  </div>
                </dl>

                {report.descriptionEn && (
                  <div className={styles.sectionBlock} style={{ gap: "var(--space-xs)" }}>
                    <span className={styles.detailTerm}>{t("reports.detail.descEnLabel")}</span>
                    <p className={["type-body-md", styles.wrapText].join(" ")}>
                      {report.descriptionEn}
                    </p>
                  </div>
                )}

                {report.descriptionMl && (
                  <div className={styles.sectionBlock} style={{ gap: "var(--space-xs)" }}>
                    <span className={styles.detailTerm}>{t("reports.detail.descMlLabel")}</span>
                    <p lang="ml" className={["type-body-md", styles.wrapText].join(" ")}>
                      {report.descriptionMl}
                    </p>
                  </div>
                )}

                <div className={styles.sectionBlock} style={{ gap: "var(--space-xs)" }}>
                  <span className={styles.detailTerm}>{t("reports.detail.selectedLocsLabel")}</span>
                  {report.locations.length === 0 ? (
                    <p className="type-body-sm muted">{t("reports.detail.noLocsSelected")}</p>
                  ) : (
                    <ul className={styles.locationDetailList}>
                      {report.locations.map((loc) => (
                        <li key={loc.publicId} className={styles.locationDetailRow}>
                          <span className="type-label-lg">
                            {localizedLocationById(loc.publicId, locations, t)}
                          </span>
                          {loc.locationHint && (
                            <span className={["type-body-sm muted", styles.wrapText].join(" ")}>
                              {t("reports.detail.hintPrefix", { hint: loc.locationHint })}
                            </span>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </Card>
          </section>

          {/* Right Column: Report Status Timeline */}
          <aside className={styles.sidebarStack} aria-label={t("reports.detail.timelineAsideAria")}>
            <Card>
              <div className={styles.sectionBlock}>
                <h2 className="type-title-lg">{t("reports.detail.timelineHeading")}</h2>

                <ol className={styles.timeline} aria-label={t("reports.detail.timelineListAria")}>
                  <li className={styles.timelineStep}>
                    <span className={styles.stepDotDone} aria-hidden="true">
                      <Icon name="check" size={14} />
                    </span>
                    <div className={styles.detailItem}>
                      <span className="type-label-lg">{t("reports.detail.stepLoggedTitle")}</span>
                      <span className="type-body-sm muted">
                        {t("reports.detail.stepLoggedDesc", { date: formatShortDate(report.createdAt) })}
                      </span>
                    </div>
                  </li>

                  <li className={styles.timelineStep}>
                    <span
                      className={
                        report.status === "open"
                          ? styles.stepDotCurrent
                          : report.status === "resolved"
                            ? styles.stepDotDone
                            : report.status === "draft"
                              ? styles.stepDotFuture
                              : styles.stepDotStopped
                      }
                      aria-hidden="true"
                    >
                      <Icon
                        name={
                          report.status === "resolved"
                            ? "check"
                            : report.status === "draft"
                              ? "clock"
                              : report.status === "open"
                                ? "search"
                                : "alert-circle"
                        }
                        size={14}
                      />
                    </span>
                    <div className={styles.detailItem}>
                      <span className="type-label-lg">
                        {report.status === "draft"
                          ? t("reports.detail.stepDraftTitle")
                          : report.status === "open"
                            ? t("reports.detail.stepOpenTitle")
                            : report.status === "withdrawn"
                              ? t("reports.detail.stepWithdrawnTitle")
                              : report.status === "expired"
                                ? t("reports.detail.stepExpiredTitle")
                                : t("reports.detail.stepCompletedTitle")}
                      </span>
                      <span className="type-body-sm muted">
                        {report.status === "draft"
                          ? t("reports.detail.stepDraftDesc")
                          : report.status === "open"
                            ? t("reports.detail.stepOpenDesc")
                            : t("reports.detail.stepClosedDesc")}
                      </span>
                    </div>
                  </li>

                  <li className={styles.timelineStep}>
                    <span
                      className={
                        report.status === "resolved" ? styles.stepDotDone : styles.stepDotFuture
                      }
                      aria-hidden="true"
                    >
                      {report.status === "resolved" && <Icon name="check" size={14} />}
                    </span>
                    <div className={styles.detailItem}>
                      <span className="type-label-lg">
                        {report.status === "resolved" ? t("status.report.resolved") : t("reports.detail.stepClaimTitle")}
                      </span>
                      <span className="type-body-sm muted">
                        {report.status === "resolved"
                          ? t("reports.detail.stepResolvedDesc")
                          : t("reports.detail.stepClaimDesc")}
                      </span>
                    </div>
                  </li>
                </ol>

                {report.status === "open" ? (
                  <RouterLinkButton
                    to={`/search?source=report&report=${report.publicId}`}
                    variant="primary"
                    fullWidth
                    leftIcon={<Icon name="search" size={16} />}
                  >
                    {t("reports.detail.checkMatches")}
                  </RouterLinkButton>
                ) : !isEditable ? (
                  <RouterLinkButton to="/owner/reports/new" variant="secondary" fullWidth>
                    {t("reports.detail.fileNewReport")}
                  </RouterLinkButton>
                ) : null}
              </div>
            </Card>
          </aside>
        </div>
      )}

      <ConfirmationDialog
        open={confirmAction === "withdraw"}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => void runTransition("withdraw")}
        title={t("reports.detail.confirmWithdrawTitle")}
        description={t("reports.detail.confirmWithdrawDesc")}
        confirmLabel={t("reports.detail.withdrawReport")}
        tone="destructive"
        busy={actionBusy}
      />

      <ConfirmationDialog
        open={confirmAction === "resolve"}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => void runTransition("resolve")}
        title={t("reports.detail.confirmResolveTitle")}
        description={t("reports.detail.confirmResolveDesc")}
        confirmLabel={t("reports.detail.markResolved")}
        busy={actionBusy}
      />

      <ConfirmationDialog
        open={Boolean(deletingImage)}
        onClose={() => setDeletingImage(null)}
        onConfirm={() => void handleDeleteImage()}
        title={t("reports.detail.confirmRemovePhotoTitle")}
        description={t("reports.detail.confirmRemovePhotoDesc")}
        confirmLabel={t("reports.detail.confirmRemovePhotoCta")}
        tone="destructive"
        busy={deletingImageBusy}
      />
    </div>
  );
}
