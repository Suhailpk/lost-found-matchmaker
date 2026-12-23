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
  claimStatusLabel,
  formatDateTime,
  formatLocationLabel,
  pickupStatusLabel,
  shortRef,
} from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import styles from "../features/claims/claims.module.css";

function safeLocationSummary(locationId: string, locations: readonly LostLocationOption[]): string {
  const match = locations.find((l) => l.publicId === locationId);
  if (match) return `${match.label} (${match.organization})`;
  return `Collection site LOC-${locationId.replace(/-/g, "").slice(0, 6).toUpperCase()}`;
}

export function OwnerHandoverDetailPage() {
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
      setLoadError("The requested handover appointment identifier is invalid.");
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
          truncated
            ? "The pickup appointment could not be found in the first 500 pickup records on your account."
            : "This handover appointment could not be found on your account.",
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
        setLoadError("Unable to load your handover appointment details right now.");
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [handoverId, refresh, validHandoverId]);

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

  const pkpRef = validHandoverId ? shortRef("PKP", handoverId) : "Pickup";
  const badge = pickup ? pickupStatusLabel(pickup.status) : { label: "Loading", tone: "neutral" as const };
  const claimBadge = claim ? claimStatusLabel(claim.status) : null;

  const itemSummary = useMemo(() => {
    if (catalogItem) {
      return catalogItem.descriptionEn || catalogItem.descriptionMl || catalogItem.category.nameEn;
    }
    if (linkedReport) {
      return linkedReport.descriptionEn || linkedReport.descriptionMl || `Item ${claim ? shortRef("ITM", claim.foundItem) : ""}`;
    }
    if (evidence.length > 0 && evidence[0].statement.trim()) {
      return evidence[0].statement.trim();
    }
    return claim ? `Recovered item ${shortRef("ITM", claim.foundItem)}` : "Recovered belonging";
  }, [catalogItem, claim, evidence, linkedReport]);

  return (
    <div className={styles.pageShell}>
      <header className={styles.headerBar}>
        <Breadcrumbs
          items={[
            { label: "Owner workspace", onClick: () => navigate("/owner") },
            { label: "Recovery & pickups", onClick: () => navigate("/owner/recovery") },
            { label: pkpRef },
          ]}
        />
        <div className={styles.headerTopRow}>
          <div className={styles.headerLead}>
            <div className={styles.eyebrowRow}>
              <span className={["type-label-sm", styles.eyebrowLabel].join(" ")}>
                Desk collection details
              </span>
              {pickup && <StatusBadge label={badge.label} tone={badge.tone} />}
              {claimBadge && <StatusBadge label={`Claim: ${claimBadge.label}`} tone={claimBadge.tone} />}
            </div>
            <h1 className="type-headline-lg">
              {pickup?.status === "completed"
                ? "Completed recovery handover"
                : pickup?.status === "cancelled"
                  ? "Cancelled pickup appointment"
                  : "Scheduled collection appointment"}
            </h1>
            {pickup && claim && (
              <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                Pickup {pkpRef} · Claim {shortRef("CLM", claim.publicId)} · Item {shortRef("ITM", claim.foundItem)}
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
              Refresh
            </Button>
            {claim && (
              <RouterLinkButton to={`/owner/claims/${claim.publicId}`} variant="secondary" size="sm">
                View claim {shortRef("CLM", claim.publicId)}
              </RouterLinkButton>
            )}
          </div>
        </div>
      </header>

      {loading ? (
        <Skeleton variant="card" count={2} label="Loading handover details" />
      ) : loadError || !pickup || !claim ? (
        <ErrorState
          eyebrow={pickupTruncated ? "Bounded lookup reached" : "Appointment unavailable"}
          title="Could not load pickup details"
          description={loadError ?? "The requested handover appointment is unavailable."}
          onRetry={validHandoverId ? () => void loadHandover() : undefined}
          actions={
            <div className={styles.actionGroup}>
              <RouterLinkButton to="/owner/recovery" variant="primary" size="sm">
                Recovery history
              </RouterLinkButton>
              <RouterLinkButton to="/owner/claims" variant="secondary" size="sm">
                My claims
              </RouterLinkButton>
            </div>
          }
        />
      ) : (
        <div className={styles.stackLg}>
          <section aria-label="Pickup status guidance">
            <h2 className="sr-only">Appointment status</h2>
            {pickup.status === "scheduled" && (
              <Alert tone="info" title="Appointment confirmed by custody desk">
                <span>
                  Visit <strong>{safeLocationSummary(pickup.location, locations)}</strong> at the scheduled time below and share your claim reference{" "}
                  <strong>{shortRef("CLM", claim.publicId)}</strong>. Staff complete in-person ownership confirmation before physical release.
                </span>
              </Alert>
            )}
            {pickup.status === "completed" && (
              <Alert
                tone="success"
                title="Together again — recovery completed"
                actions={
                  <RouterLinkButton to="/owner/recovery" variant="secondary" size="sm">
                    Open recovery history
                  </RouterLinkButton>
                }
              >
                <span>
                  Your belonging was released on{" "}
                  <strong>{pickup.completedAt ? formatDateTime(pickup.completedAt) : formatDateTime(pickup.scheduledFor)}</strong> at{" "}
                  <strong>{safeLocationSummary(pickup.location, locations)}</strong>.
                </span>
              </Alert>
            )}
            {pickup.status === "cancelled" && (
              <Alert tone="warning" title="This pickup appointment was cancelled">
                <span>
                  {claim.status === "approved"
                    ? "Your claim remains approved; custody staff can schedule a replacement desk appointment."
                    : "Check your ownership claim status for the current review outcome."}
                </span>
              </Alert>
            )}
          </section>

          <div className={styles.twoColSplit}>
            <aside className={styles.archivalPanel} aria-labelledby="handover-item-heading">
              <div className={styles.evidenceHeader}>
                <h2 id="handover-item-heading" className="type-title-md">
                  Claimed belonging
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
                  Public catalog photographs and summaries are automatically withheld while an item is reserved or returned for privacy protection.
                </p>
              )}

              {claim.lostReport && (
                <div className={styles.tintedPanel}>
                  <span className="type-label-sm">Linked lost report</span>
                  <span className="type-mono-sm">{shortRef("RPT", claim.lostReport)}</span>
                  {linkedReport && (
                    <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
                      Status: <strong>{linkedReport.status}</strong> ·{" "}
                      {linkedReport.locations.length > 0
                        ? formatLocationLabel(linkedReport.locations[0].publicId, locations)
                        : ""}
                    </span>
                  )}
                  <Link to={`/owner/reports/${claim.lostReport}`} className={styles.inlineLink}>
                    Open lost report
                  </Link>
                </div>
              )}
            </aside>

            <section className={styles.archivalPanel} aria-labelledby="handover-logistics-heading">
              <h2 id="handover-logistics-heading" className="type-headline-md">
                Appointment &amp; collection details
              </h2>

              <dl className={styles.metaGrid}>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">Pickup reference</dt>
                  <dd className="type-mono-sm">{pkpRef}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">Scheduled appointment</dt>
                  <dd className="type-body-md">{formatDateTime(pickup.scheduledFor)}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">Authorized collection desk</dt>
                  <dd className="type-body-md">{safeLocationSummary(pickup.location, locations)}</dd>
                </div>
                <div className={styles.metaRow}>
                  <dt className="type-label-sm">Pickup status</dt>
                  <dd className="type-body-md">{badge.label}</dd>
                </div>
                {pickup.completedAt && (
                  <div className={styles.metaRow}>
                    <dt className="type-label-sm">Completed at</dt>
                    <dd className="type-body-md">{formatDateTime(pickup.completedAt)}</dd>
                  </div>
                )}
              </dl>

              <div className={styles.tintedPanel}>
                <span className="type-label-sm">Collection guidance</span>
                <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)", margin: 0 }}>
                  Quote claim reference <strong>{shortRef("CLM", claim.publicId)}</strong> at the reception desk. Staff inspect the belonging with you and confirm your distinguishing evidence before completion. Online rescheduling, OTP codes, and document uploads are not used in this workflow; contact the custody desk if your slot needs adjustment.
                </p>
              </div>

              <div className={styles.actionGroup}>
                <RouterLinkButton to={`/owner/claims/${claim.publicId}`} variant="primary" size="sm">
                  Back to claim {shortRef("CLM", claim.publicId)}
                </RouterLinkButton>
                <RouterLinkButton to="/owner/recovery" variant="secondary" size="sm">
                  All recoveries &amp; pickups
                </RouterLinkButton>
              </div>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
