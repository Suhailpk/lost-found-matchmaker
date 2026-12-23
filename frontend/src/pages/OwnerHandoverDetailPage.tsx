import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getCatalogItemDetail, type CatalogItemDetail } from "../api/catalogApi";
import { getOwnerClaim, listOwnerClaimEvidence, type ClaimEvidenceItem, type OwnerClaim } from "../api/claimsApi";
import {
  getLostReport,
  listLostLocations,
  OwnerApiError,
  type LostLocationOption,
  type LostReport,
} from "../api/ownerReportsApi";
import { findOwnerPickupById, type PickupRecord } from "../api/pickupsApi";
import { isValidUuid } from "../auth/sessionContract";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  Breadcrumbs,
  Button,
  ErrorState,
  Icon,
  Skeleton,
  StatusBadge,
} from "../components";
import {
  formatLocationLabel,
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import {
  localizedCategoryTitle,
  localizedClaimStatusBadge,
  localizedPickupStatusBadge,
  localizedReportStatusBadge,
  useI18n,
  type TranslationVars,
} from "../i18n";
import type { TranslationKey } from "../i18n";
import styles from "../features/claims/claims.module.css";

function safeLocationSummary(
  locationId: string,
  locations: readonly LostLocationOption[],
  t: (key: TranslationKey, vars?: TranslationVars) => string,
): string {
  const match = locations.find((l) => l.publicId === locationId);
  if (match) return `${match.label} (${match.organization})`;
  return t("recovery.siteFallback", { code: `LOC-${locationId.replace(/-/g, "").slice(0, 6).toUpperCase()}` });
}

export function OwnerHandoverDetailPage() {
  const { locale, t, translateDynamicKey, biText, formatDateTime } = useI18n();
  const { handoverId = "" } = useParams();
  const navigate = useNavigate();
  const { session, refresh } = useAuth();
  const validHandoverId = isValidUuid(handoverId);

  const [pickup, setPickup] = useState<PickupRecord | null>(null);
  const [pickupTruncated, setPickupTruncated] = useState(false);
  const [claim, setClaim] = useState<OwnerClaim | null>(null);
  const [locations, setLocations] = useState<LostLocationOption[]>([]);
  const [catalogItem, setCatalogItem] = useState<CatalogItemDetail | null>(null);
  const [linkedReport, setLinkedReport] = useState<LostReport | null>(null);
  const [evidence, setEvidence] = useState<ClaimEvidenceItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadHandover = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setLoadError(null);

    if (!validHandoverId) {
      setPickup(null);
      setLoadError(t("handover.invalidId"));
      setLoading(false);
      return;
    }

    try {
      const [{ pickup: foundPickup, truncated }, locs] = await Promise.all([
        findOwnerPickupById(handoverId, controller.signal),
        listLostLocations(controller.signal).catch(() => [] as LostLocationOption[]),
      ]);
      if (controller.signal.aborted) return;

      setLocations(locs);
      setPickupTruncated(truncated);

      if (!foundPickup) {
        setPickup(null);
        setLoadError(
          truncated ? t("handover.notFoundTruncated") : t("handover.notFound"),
        );
        setLoading(false);
        return;
      }

      setPickup(foundPickup);

      const claimData = await getOwnerClaim(foundPickup.claim, controller.signal);
      if (controller.signal.aborted) return;
      setClaim(claimData);

      const [itemRes, reportRes, evRes] = await Promise.allSettled([
        getCatalogItemDetail(claimData.foundItem, controller.signal),
        claimData.lostReport
          ? getLostReport(claimData.lostReport, controller.signal)
          : Promise.resolve(null),
        listOwnerClaimEvidence(claimData.publicId, controller.signal),
      ]);
      if (controller.signal.aborted) return;

      setCatalogItem(itemRes.status === "fulfilled" ? itemRes.value : null);
      setLinkedReport(reportRes.status === "fulfilled" ? reportRes.value : null);
      setEvidence(evRes.status === "fulfilled" ? evRes.value : []);
    } catch (err) {
      if (controller.signal.aborted) return;
      if (err instanceof OwnerApiError) {
        if (err.status === 401 || err.status === 403) void refresh();
        setLoadError(err.message);
      } else {
        setLoadError(t("handover.loadErr"));
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [handoverId, refresh, t, validHandoverId]);

  useEffect(() => {
    if (session.status !== "authenticated") {
      setPickup(null);
      setClaim(null);
      setCatalogItem(null);
      setLinkedReport(null);
      setEvidence([]);
      return;
    }
    void loadHandover();

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void loadHandover();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      abortRef.current?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadHandover, session.status]);

  const pkpRef = validHandoverId ? shortRef("PKP", handoverId) : t("handover.fallbackRef");
  const badge = pickup
    ? localizedPickupStatusBadge(pickup.status, translateDynamicKey)
    : { label: t("state.loading"), tone: "neutral" as const };
  const claimBadge = claim ? localizedClaimStatusBadge(claim.status, translateDynamicKey) : null;

  const itemSummary = useMemo(() => {
    if (catalogItem) {
      return biText(catalogItem.descriptionEn, catalogItem.descriptionMl) || localizedCategoryTitle(catalogItem.category, locale);
    }
    if (linkedReport) {
      return biText(linkedReport.descriptionEn, linkedReport.descriptionMl) || t("recovery.claimedItemTitle", { ref: claim ? shortRef("ITM", claim.foundItem) : "" });
    }
    if (evidence.length > 0 && evidence[0].statement.trim()) {
      return evidence[0].statement.trim();
    }
    return claim ? t("claimsList.recoveredItemTitle", { ref: shortRef("ITM", claim.foundItem) }) : t("handover.fallbackItem");
  }, [biText, catalogItem, claim, evidence, linkedReport, locale, t]);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: t("handover.breadWorkspace"), onClick: () => navigate("/owner") },
            { label: t("handover.breadRecovery"), onClick: () => navigate("/owner/recovery") },
            { label: pkpRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                {t("handover.eyebrow")}
              </span>
              {pickup && <StatusBadge label={badge.label} tone={badge.tone} />}
              {claimBadge && <StatusBadge label={t("recovery.claimStatusBadge", { status: claimBadge.label })} tone={claimBadge.tone} />}
            </div>
            <h1 className="type-headline-lg">
              {pickup?.status === "completed"
                ? t("handover.titleCompleted")
                : pickup?.status === "cancelled"
                  ? t("handover.titleCancelled")
                  : t("handover.titleScheduled")}
            </h1>
            {pickup && claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                {t("handover.metaLine", {
                  pkp: pkpRef,
                  clm: shortRef("CLM", claim.publicId),
                  itm: shortRef("ITM", claim.foundItem),
                })}
              </p>
            )}
          </div>
          <div className={styles.headerActions}>
            <Button
              variant="secondary"
              size="sm"
              leftIcon={<Icon name="refresh" size={16} />}
              onClick={() => void loadHandover()}
              disabled={loading}
            >
              {t("action.refresh")}
            </Button>
            {claim && (
              <RouterLinkButton to={`/owner/claims/${claim.publicId}`} variant="secondary" size="sm">
                {t("handover.viewClaimBtn", { clm: shortRef("CLM", claim.publicId) })}
              </RouterLinkButton>
            )}
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={2} label={t("handover.loadingLabel")} />
      ) : loadError || !pickup || !claim ? (
        <ErrorState
          eyebrow={pickupTruncated ? t("handover.errTruncatedEyebrow") : t("handover.errEyebrow")}
          title={t("handover.errTitle")}
          description={loadError ?? t("handover.errFallback")}
          onRetry={validHandoverId ? () => void loadHandover() : undefined}
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/owner/recovery" variant="primary" size="sm">
                {t("claimDetail.recoveryHistory")}
              </RouterLinkButton>
              <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
                {t("claimNew.myClaims")}
              </RouterLinkButton>
            </div>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          <section aria-label={t("handover.guidanceAria")}>
            <h2 className="sr-only">{t("handover.guidanceSrHeading")}</h2>
            {pickup.status === "scheduled" && (
              <Alert tone="info" title={t("handover.confirmedAlert")}>
                <span>
                  {t("handover.confirmedPrefix")}{" "}
                  <strong>{safeLocationSummary(pickup.location, locations, t)}</strong>{" "}
                  {t("handover.confirmedMid")}{" "}
                  <strong>{shortRef("CLM", claim.publicId)}</strong>
                  {t("handover.confirmedSuffix")}
                </span>
              </Alert>
            )}
            {pickup.status === "completed" && (
              <Alert
                tone="success"
                title={t("handover.completedAlert")}
                actions={
                  <RouterLinkButton to="/owner/recovery" variant="secondary" size="sm">
                    {t("handover.openRecoveryBtn")}
                  </RouterLinkButton>
                }
              >
                <span>
                  {t("handover.completedPrefix")}{" "}
                  <strong>{pickup.completedAt ? formatDateTime(pickup.completedAt) : formatDateTime(pickup.scheduledFor)}</strong>{" "}
                  {t("handover.completedAtWord")}{" "}
                  <strong>{safeLocationSummary(pickup.location, locations, t)}</strong>.
                </span>
              </Alert>
            )}
            {pickup.status === "cancelled" && (
              <Alert tone="warning" title={t("handover.cancelledAlert")}>
                <span>
                  {claim.status === "approved"
                    ? t("handover.cancelledApproved")
                    : t("handover.cancelledOther")}
                </span>
              </Alert>
            )}
          </section>

          <div className={styles.twoColSplit}>
            <aside className={styles.archivalPanel} aria-labelledby="handover-item-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="handover-item-heading" className="type-title-md">
                  {t("handover.claimedBelonging")}
                </h2>
                <span className="type-mono-sm" style={{ color: "var(--color-primary)" }}>
                  {shortRef("ITM", claim.foundItem)}
                </span>
              </div>

              <p className={["type-title-md", styles.wrapText].join(" ")} style={{ margin: 0 }}>
                {itemSummary}
              </p>

              {!catalogItem && (
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("handover.privacyWithheld")}
                </p>
              )}

              {claim.lostReport && (
                <div className={styles.tintedPanel}>
                  <span className="type-label-sm">{t("handover.linkedReportHeading")}</span>
                  <span className="type-mono-sm">{shortRef("RPT", claim.lostReport)}</span>
                  {linkedReport && (
                    <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                      {t("handover.reportStatusLine")}{" "}
                      <strong>{localizedReportStatusBadge(linkedReport.status, translateDynamicKey).label}</strong> ·{" "}
                      {linkedReport.locations.length > 0
                        ? formatLocationLabel(linkedReport.locations[0].publicId, locations)
                        : ""}
                    </span>
                  )}
                  <Link to={`/owner/reports/${claim.lostReport}`} className={styles.inlineLink}>
                    {t("handover.openLostReport")}
                  </Link>
                </div>
              )}
            </aside>

            <section className={styles.archivalPanel} aria-labelledby="handover-logistics-heading">
              <h2 id="handover-logistics-heading" className="type-headline-md">
                {t("handover.logisticsHeading")}
              </h2>

              <dl className={styles.metaGrid}>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">{t("handover.dtPickupRef")}</dt>
                  <dd className="type-mono-sm">{pkpRef}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">{t("handover.dtScheduled")}</dt>
                  <dd className="type-body-md">{formatDateTime(pickup.scheduledFor)}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">{t("handover.dtDesk")}</dt>
                  <dd className="type-body-md">{safeLocationSummary(pickup.location, locations, t)}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">{t("handover.dtStatus")}</dt>
                  <dd className="type-body-md">{badge.label}</dd>
                </div>
                {pickup.completedAt && (
                  <div className={styles.metaRow}>
                    <dt className="type-label-sm">{t("handover.dtCompleted")}</dt>
                    <dd className="type-body-md">{formatDateTime(pickup.completedAt)}</dd>
                  </div>
                )}
              </dl>

              <div className={styles.tintedPanel}>
                <span className="type-label-sm">{t("handover.guidanceLabel")}</span>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  {t("handover.noFakeCodesPrefix")}{" "}
                  <strong>{shortRef("CLM", claim.publicId)}</strong>{" "}
                  {t("handover.noFakeCodesSuffix")}
                </p>
              </div>

              <div className={styles.actionGroup}>
                <RouterLinkButton to={`/owner/claims/${claim.publicId}`} variant="primary" size="sm">
                  {t("handover.backToClaim", { clm: shortRef("CLM", claim.publicId) })}
                </RouterLinkButton>
                <RouterLinkButton to="/owner/recovery" variant="secondary" size="sm">
                  {t("handover.allRecoveries")}
                </RouterLinkButton>
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
