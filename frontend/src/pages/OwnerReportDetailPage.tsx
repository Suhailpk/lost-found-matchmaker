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
import {
  formatCategoryLabel,
  formatDateRange,
  formatLocationLabel,
  formatTimestamp,
  reportStatusBadge,
  shortRef,
  summarizeReportHeading,
} from "../features/owner/reportPresentation";

export function OwnerReportDetailPage() {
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
            : "We could not load this lost report.",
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
          ? "Lost report is now open and active."
          : action === "resolve"
            ? "Lost report marked as resolved."
            : "Lost report has been withdrawn.",
      );
    } catch (err) {
      setConfirmAction(null);
      setActionError(
        err instanceof OwnerApiError
          ? err.message
          : "The report status could not be updated.",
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
      setActionSuccess("Reference photograph removed.");
    } catch (err) {
      setDeletingImage(null);
      setActionError(
        err instanceof OwnerApiError
          ? err.message
          : "The photograph could not be deleted.",
      );
    } finally {
      setDeletingImageBusy(false);
    }
  }

  if (loading) {
    return (
      <div className={styles.pageCompact} aria-label="Loading report details">
        <Skeleton variant="short-text" count={1} label="Loading report header" />
        <Skeleton variant="card" count={2} label="Loading report details" />
      </div>
    );
  }

  if (notFound || !report) {
    return (
      <ErrorState
        eyebrow="404 • Report Not Found"
        title="Lost report not found"
        description="This lost report could not be found under your account, or you do not have access to inspect it."
        actions={
          <RouterLinkButton to="/owner/reports" variant="primary">
            Back to my reports
          </RouterLinkButton>
        }
      />
    );
  }

  if (loadError) {
    return (
      <ErrorState
        eyebrow="Report unavailable"
        title="Could not load lost report"
        description={loadError}
        onRetry={() => void loadDetail()}
      />
    );
  }

  const isEditable = report.status === "draft" || report.status === "open";
  const badge = reportStatusBadge(report.status);
  const heading = summarizeReportHeading(report, categories);

  const activeLocationIds = new Set(locations.map((l) => l.publicId));
  const hasEligibleLocation = report.locations.some((l) => activeLocationIds.has(l.publicId));

  return (
    <div className={styles.pageCompact}>
      <div className={styles.topBar}>
        <div className={styles.topBarCopy}>
          <Link to="/owner/reports" className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>Back to my reports</span>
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
                Edit details
              </Button>
            )}
            {report.status === "draft" && (
              <Button
                variant="primary"
                busy={actionBusy && confirmAction === null}
                disabled={actionBusy}
                onClick={() => void runTransition("open")}
              >
                Open report
              </Button>
            )}
            {report.status === "open" && (
              <Button
                variant="primary"
                disabled={actionBusy}
                onClick={() => setConfirmAction("resolve")}
              >
                Mark as resolved
              </Button>
            )}
            {isEditable && (
              <Button
                variant="destructive"
                disabled={actionBusy}
                onClick={() => setConfirmAction("withdraw")}
              >
                Withdraw report
              </Button>
            )}
          </div>
        )}
      </div>

      {actionSuccess && (
        <Alert tone="success">{actionSuccess}</Alert>
      )}
      {actionError && (
        <Alert tone="error" title="Action could not be completed">
          {actionError}
        </Alert>
      )}

      {report.status === "draft" && !hasEligibleLocation && !editing && (
        <Alert tone="info" title="Location needed before opening">
          This draft can be edited freely, and needs at least one active custody location before opening for search.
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
            setActionSuccess("Lost report details saved.");
          }}
        />
      ) : (
        <div className={styles.twoCol}>
          {/* Left Column: Private Photos & Metadata */}
          <section className={styles.sectionBlock} aria-label="Reported item information">
            <Card
              header={
                <div className={styles.reportMetaRow} style={{ justifyContent: "space-between" }}>
                  <h2 className="type-title-lg">Private reference photographs</h2>
                  <StatusBadge label="Owner-only access" tone="neutral" icon="lock" />
                </div>
              }
            >
              <PhotoGrid
                items={images.map((img, idx) => ({
                  id: img.publicId,
                  src: img.originalUrl,
                  alt: `Reference photograph ${idx + 1} for ${heading}`,
                  caption: `Photo #${img.position + 1} • Private`,
                  action: isEditable ? (
                    <Button
                      variant="quiet"
                      size="sm"
                      leftIcon={<Icon name="trash" size={16} />}
                      onClick={() => setDeletingImage(img)}
                    >
                      Remove
                    </Button>
                  ) : undefined,
                }))}
                emptyMessage={
                  isEditable
                    ? "No reference photographs attached yet. Use Edit details to add a private JPEG or PNG photograph."
                    : "No reference photographs attached to this report."
                }
              />
            </Card>

            <Card>
              <div className={styles.sectionBlock}>
                <h2 className="type-title-lg">Reported details</h2>

                <dl className={styles.detailList}>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>Category</dt>
                    <dd className={styles.detailValue}>
                      {formatCategoryLabel(report.category, categories)}
                    </dd>
                  </div>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>Approximate date lost</dt>
                    <dd className={styles.detailValue}>
                      {formatDateRange(report.lostFrom, report.lostUntil)}
                    </dd>
                  </div>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>Report reference</dt>
                    <dd className="type-mono-sm" style={{ margin: 0 }}>
                      {report.publicId}
                    </dd>
                  </div>
                  <div className={styles.detailItem}>
                    <dt className={styles.detailTerm}>Logged date</dt>
                    <dd className={styles.detailValue}>{formatTimestamp(report.createdAt)}</dd>
                  </div>
                </dl>

                {report.descriptionEn && (
                  <div className={styles.sectionBlock} style={{ gap: "var(--space-xs)" }}>
                    <span className={styles.detailTerm}>Description (English)</span>
                    <p className={["type-body-md", styles.wrapText].join(" ")}>
                      {report.descriptionEn}
                    </p>
                  </div>
                )}

                {report.descriptionMl && (
                  <div className={styles.sectionBlock} style={{ gap: "var(--space-xs)" }}>
                    <span className={styles.detailTerm}>Description (Malayalam / Manglish)</span>
                    <p lang="ml" className={["type-body-md", styles.wrapText].join(" ")}>
                      {report.descriptionMl}
                    </p>
                  </div>
                )}

                <div className={styles.sectionBlock} style={{ gap: "var(--space-xs)" }}>
                  <span className={styles.detailTerm}>Selected custody locations</span>
                  {report.locations.length === 0 ? (
                    <p className="type-body-sm muted">No locations selected yet.</p>
                  ) : (
                    <ul className={styles.locationDetailList}>
                      {report.locations.map((loc) => (
                        <li key={loc.publicId} className={styles.locationDetailRow}>
                          <span className="type-label-lg">
                            {formatLocationLabel(loc.publicId, locations)}
                          </span>
                          {loc.locationHint && (
                            <span className={["type-body-sm muted", styles.wrapText].join(" ")}>
                              Hint: {loc.locationHint}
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
          <aside className={styles.sidebarStack} aria-label="Report lifecycle timeline">
            <Card>
              <div className={styles.sectionBlock}>
                <h2 className="type-title-lg">Report timeline</h2>

                <ol className={styles.timeline} aria-label="Report status timeline">
                  <li className={styles.timelineStep}>
                    <span className={styles.stepDotDone} aria-hidden="true">
                      <Icon name="check" size={14} />
                    </span>
                    <div className={styles.detailItem}>
                      <span className="type-label-lg">Report logged</span>
                      <span className="type-body-sm muted">
                        Saved privately under your account ({formatTimestamp(report.createdAt)}).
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
                          ? "Draft — awaiting submission"
                          : report.status === "open"
                            ? "Open — active for search"
                            : report.status === "withdrawn"
                              ? "Withdrawn by owner"
                              : report.status === "expired"
                                ? "Expired report window"
                                : "Active search completed"}
                      </span>
                      <span className="type-body-sm muted">
                        {report.status === "draft"
                          ? "Select an eligible location and open the report when ready."
                          : report.status === "open"
                            ? "You can search the archive anytime or update details if you remember more."
                            : "This report is closed and read-only."}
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
                        {report.status === "resolved" ? "Resolved" : "Claim & recovery"}
                      </span>
                      <span className="type-body-sm muted">
                        {report.status === "resolved"
                          ? "This lost-item report has been marked resolved."
                          : "Inspect possible matches and submit an ownership claim for staff verification."}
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
                    Check archive for matches
                  </RouterLinkButton>
                ) : !isEditable ? (
                  <RouterLinkButton to="/owner/reports/new" variant="secondary" fullWidth>
                    File a new report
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
        title="Withdraw this lost report?"
        description="Withdrawing closes this report permanently so it can no longer be edited or reopened. You can always file a new report later."
        confirmLabel="Withdraw report"
        tone="destructive"
        busy={actionBusy}
      />

      <ConfirmationDialog
        open={confirmAction === "resolve"}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => void runTransition("resolve")}
        title="Mark report as resolved?"
        description="Confirm that this belonging has been found or no longer requires active tracking. Resolved reports become read-only."
        confirmLabel="Mark as resolved"
        busy={actionBusy}
      />

      <ConfirmationDialog
        open={Boolean(deletingImage)}
        onClose={() => setDeletingImage(null)}
        onConfirm={() => void handleDeleteImage()}
        title="Remove reference photograph?"
        description="This private photograph will be scheduled for deletion and removed from your report immediately."
        confirmLabel="Remove photograph"
        tone="destructive"
        busy={deletingImageBusy}
      />
    </div>
  );
}
