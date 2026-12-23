import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  CatalogApiError,
  getCatalogItemDetail,
  ITEM_UNAVAILABLE_MESSAGE,
  type CatalogItemDetail,
} from "../api/catalogApi";
import { getLostReport, OwnerApiError } from "../api/ownerReportsApi";
import { isValidUuid } from "../auth/sessionContract";
import { useAuth } from "../auth/AuthContext";
import {
  Alert,
  Button,
  ErrorState,
  Icon,
  ImagePreview,
  LoadingSpinner,
  StatusBadge,
} from "../components";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import { shortRef } from "../features/owner/reportPresentation";
import { CandidateComparisonPanel } from "../features/search/CandidateComparisonPanel";
import { PublicImageGallery } from "../features/search/PublicImageGallery";
import { useSearchSession } from "../features/search/SearchSessionContext";
import styles from "../features/search/search.module.css";
import { localizedCategoryTitle, localizedDateRange, useI18n } from "../i18n";

export function MatchDetailPage() {
  const { locale, t, formatNumber } = useI18n();
  const { itemId = "" } = useParams();
  const { refresh } = useAuth();
  const {
    searchResponse,
    querySnapshot,
    selectedCompareIds,
    unavailableItemIds,
    liveCatalogById,
    toggleCompareCandidate,
    setCompareSelection,
    markItemUnavailable,
    syncLiveCatalogDetail,
    getBackToResultsHref,
  } = useSearchSession();

  const [detail, setDetail] = useState<CatalogItemDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<CatalogApiError | null>(null);
  const [revokedNotice, setRevokedNotice] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const requestGenRef = useRef(0);

  const tRef = useRef(t);
  tRef.current = t;
  const loadDetail = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const gen = ++requestGenRef.current;

    setLoading(true);
    setError(null);
    setRevokedNotice(false);
    setDetail(null);

    if (!isValidUuid(itemId)) {
      setError(new CatalogApiError(400, "invalid_id", tRef.current("matchDetail.unavailableDefault")));
      setLoading(false);
      return;
    }

    try {
      const liveItem = await getCatalogItemDetail(itemId, controller.signal);
      if (controller.signal.aborted || requestGenRef.current !== gen) return;
      setDetail(liveItem);
      syncLiveCatalogDetail(liveItem);

      // If in-memory saved report anchor exists, lightly verify report still exists on server if desired is optional;
      // never mutate or fabricate report data if missing.
      if (querySnapshot?.source === "report" && querySnapshot.report) {
        getLostReport(querySnapshot.report.publicId, controller.signal).catch((rptErr) => {
          if (rptErr instanceof OwnerApiError && rptErr.status === 403) {
            void refresh();
          }
        });
      }
    } catch (err) {
      if (controller.signal.aborted || requestGenRef.current !== gen) return;
      if (err instanceof CatalogApiError) {
        if (err.code === "unavailable" || err.code === "invalid_id") {
          markItemUnavailable(itemId);
        } else if (err.code === "forbidden") {
          void refresh();
        }
        setDetail(null);
        setError(err);
      } else {
        setDetail(null);
        setError(
          new CatalogApiError(0, "network", tRef.current("matchDetail.networkErr")),
        );
      }
    } finally {
      if (requestGenRef.current === gen) {
        setLoading(false);
      }
    }
  }, [itemId, markItemUnavailable, querySnapshot, refresh, syncLiveCatalogDetail]);

  useEffect(() => {
    void loadDetail();
    return () => {
      abortRef.current?.abort();
      requestGenRef.current += 1;
      setDetail(null);
    };
  }, [loadDetail]);

  const backToSearchHref = getBackToResultsHref();
  const hasActiveSearchResults = Boolean(searchResponse && searchResponse.results.length > 0);
  const rankIdx = searchResponse
    ? searchResponse.results.findIndex((r) => r.itemId === itemId)
    : -1;
  const refBadge = isValidUuid(itemId) ? shortRef("ITM", itemId) : t("matchDetail.invalidRef");

  if (loading) {
    return (
      <div className={styles.page} aria-label={t("matchDetail.loadingAria")}>
        <div className={styles.detailTopBar}>
          <Link to={backToSearchHref} className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>{t("matchDetail.backToMatches")}</span>
          </Link>
          <span className="type-mono-sm muted">{refBadge}</span>
        </div>
        <div className={styles.loadingPanel}>
          <LoadingSpinner label={t("matchDetail.loadingStatus")} />
        </div>
      </div>
    );
  }

  if (error) {
    const isUnavailable = error.code === "unavailable" || error.code === "invalid_id";
    return (
      <div className={styles.page}>
        <div className={styles.detailTopBar}>
          <Link to={backToSearchHref} className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>{hasActiveSearchResults ? t("matchDetail.backToMatches") : t("matchDetail.goToSearch")}</span>
          </Link>
          <span className="type-mono-sm muted">{refBadge}</span>
        </div>

        {isUnavailable ? (
          <section className={styles.unavailableCard} aria-labelledby="item-unavailable-heading">
            <StatusBadge label={t("matchDetail.unavailableBadge")} tone="warning" icon="alert-circle" />
            <h1 id="item-unavailable-heading" className="type-headline-md">
              {error.message === ITEM_UNAVAILABLE_MESSAGE ? t("matchDetail.unavailableDefault") : error.message}
            </h1>
            <p className="type-body-md muted" style={{ maxWidth: "56ch" }}>
              {t("matchDetail.unavailableNote")}
            </p>
            <div className={styles.unavailableActions}>
              <RouterLinkButton to={backToSearchHref} variant="primary">
                {hasActiveSearchResults ? t("matchDetail.returnResults") : t("matchDetail.runNewSearch")}
              </RouterLinkButton>
              <RouterLinkButton to="/owner/reports" variant="secondary">
                {t("route.ownerReports")}
              </RouterLinkButton>
            </div>
          </section>
        ) : (
          <ErrorState
            eyebrow={t("matchDetail.checkFailedEyebrow")}
            title={t("matchDetail.checkFailedTitle")}
            description={error.message}
            onRetry={() => void loadDetail()}
          />
        )}
      </div>
    );
  }

  if (!detail) return null;

  const primaryDesc = detail.descriptionEn.trim() || detail.descriptionMl.trim();
  const hasBilingualDiff = Boolean(detail.descriptionEn.trim() && detail.descriptionMl.trim());
  const categoryTitle = localizedCategoryTitle(detail.category, locale);
  const categoryText = detail.category.nameMl
    ? `${detail.category.nameEn} · ${detail.category.nameMl}`
    : detail.category.nameEn;

  const livePreviews = detail.previews;
  const rankLabel =
    rankIdx >= 0 && searchResponse
      ? t("matchDetail.rankHeader", {
          rank: formatNumber(rankIdx + 1),
          total: formatNumber(searchResponse.results.length),
          ref: shortRef("ITM", detail.publicId),
        })
      : t("matchDetail.publicHeader", { ref: shortRef("ITM", detail.publicId) });

  // Factual attribute cues (never AI confidence percentages)
  const comparisonCues: string[] = [];
  if (querySnapshot) {
    if (querySnapshot.source === "adhoc") {
      comparisonCues.push(
        querySnapshot.queryImage
          ? livePreviews.length > 0
            ? t("matchDetail.cueVisualPair")
            : t("matchDetail.cuePhotoUploadedNoPreview")
          : t("matchDetail.cueTextOnly"),
      );
      if (querySnapshot.categoryId) {
        const matchesCat = querySnapshot.categoryId === detail.category.publicId;
        comparisonCues.push(
          matchesCat
            ? t("matchDetail.cueCategoryMatches", { cat: categoryTitle })
            : t("matchDetail.cueCategoryDiffers", { cat: categoryTitle }),
        );
      }
      if (querySnapshot.locationLabels.length > 0) {
        comparisonCues.push(
          t("matchDetail.cueZoneChecked", {
            zone: detail.location.label,
            scope: querySnapshot.locationLabels.join(", "),
          }),
        );
      }
    } else if (querySnapshot.report) {
      comparisonCues.push(
        querySnapshot.report.category === detail.category.publicId
          ? t("matchDetail.cueReportCatMatch", {
              ref: shortRef("RPT", querySnapshot.report.publicId),
              cat: categoryTitle,
            })
          : t("matchDetail.cueReportCatDiff", {
              ref: shortRef("RPT", querySnapshot.report.publicId),
              cat: categoryTitle,
            }),
      );
      comparisonCues.push(
        querySnapshot.reportPreviewUrl && livePreviews.length > 0
          ? t("matchDetail.cueReportVisualPair")
          : t("matchDetail.cueReportTextOnly"),
      );
    }
  }

  return (
    <div className={styles.page}>
      <div className={styles.detailTopBar}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "var(--space-md)" }}>
          <Link to={backToSearchHref} className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>{hasActiveSearchResults ? t("matchDetail.backToMatches") : t("matchDetail.goToSearch")}</span>
          </Link>
          <span className="type-mono-sm muted">{rankLabel}</span>
        </div>

        <Button
          type="button"
          variant="secondary"
          size="sm"
          leftIcon={<Icon name="refresh" size={16} />}
          onClick={() => void loadDetail()}
        >
          {t("matchDetail.refreshLiveStatus")}
        </Button>
      </div>

      {searchResponse && searchResponse.results.length > 1 && (
        <nav aria-label={t("matchDetail.switchCandidatesAria")} className={styles.candidateSwitcherBar}>
          <span className="type-label-sm muted">{t("matchDetail.rankedCandidates")}</span>
          {searchResponse.results.map((cand, index) => {
            const unavailable = Boolean(unavailableItemIds[cand.itemId]);
            const isCurrent = cand.itemId === detail.publicId;
            return (
              <Link
                key={cand.itemId}
                to={`/search/match/${cand.itemId}`}
                aria-current={isCurrent ? "page" : undefined}
                className={[
                  styles.candidateSwitchPill,
                  isCurrent ? styles.candidateSwitchActive : "",
                  unavailable ? styles.candidateSwitchUnavailable : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
              >
                <span>
                  #{formatNumber(index + 1)} · {shortRef("ITM", cand.itemId)}
                </span>
                {unavailable && <span>{t("matchDetail.unavailableTag")}</span>}
              </Link>
            );
          })}
        </nav>
      )}

      {revokedNotice && (
        <Alert tone="warning" title={t("matchDetail.revokedTitle")}>
          {t("matchDetail.revokedDesc")}
        </Alert>
      )}

      {/* Side-by-Side Comparison Section (Stitch match_detail_comparison_desktop / mobile) */}
      <section className={styles.comparisonSurface} aria-labelledby="compare-detail-heading">
        <div className={styles.comparisonHeader}>
          <div className={styles.inlineMeta}>
            <h1 id="compare-detail-heading" className="type-headline-md">
              {querySnapshot ? t("matchDetail.compareWithQuery") : t("matchDetail.publicItemHeading")}
            </h1>
            <StatusBadge label={t("matchDetail.eligibleBadge")} tone="success" icon="check-circle" />
          </div>
          <p className="type-body-md muted">
            {querySnapshot ? t("matchDetail.compareSubWithQuery") : t("matchDetail.compareSubDirect")}
          </p>
        </div>

        <div className={styles.comparisonColumns}>
          {/* Column 1: Live Authoritative Recovered Archive Item */}
          <article className={styles.comparePanelCard} aria-labelledby="archive-item-card-title">
            <div className={styles.inlineMeta}>
              <span className="type-label-lg" style={{ color: "var(--color-primary)" }}>
                {t("matchDetail.recoveredArchiveLabel")}
              </span>
              <span className={styles.monoChip}>{shortRef("ITM", detail.publicId)}</span>
            </div>

            <PublicImageGallery
              previews={livePreviews}
              itemTitle={categoryTitle}
              descriptionSummary={primaryDesc}
              onPreviewRevoked={() => setRevokedNotice(true)}
            />

            <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
              <h2 id="archive-item-card-title" className="type-title-lg">
                {categoryTitle}
              </h2>
              <p className={["type-body-md", styles.wrapText].join(" ")}>
                {detail.descriptionEn.trim() || t("matchDetail.noEnSummary")}
              </p>
              {hasBilingualDiff && (
                <p lang="ml" className={["type-body-md muted", styles.wrapText].join(" ")}>
                  {detail.descriptionMl}
                </p>
              )}
              {!detail.descriptionEn.trim() && detail.descriptionMl.trim() && (
                <p lang="ml" className={["type-body-md", styles.wrapText].join(" ")}>
                  {detail.descriptionMl}
                </p>
              )}
            </div>

            <dl className={styles.detailMetaGrid}>
              <div className={styles.detailMetaItem}>
                <dt className="type-label-sm muted">{t("reports.detail.categoryLabel")}</dt>
                <dd className={["type-body-sm", styles.wrapText].join(" ")}>{categoryText}</dd>
              </div>
              <div className={styles.detailMetaItem}>
                <dt className="type-label-sm muted">{t("matchDetail.approxFoundZone")}</dt>
                <dd className={["type-body-sm", styles.wrapText].join(" ")}>{detail.location.label}</dd>
              </div>
              <div className={styles.detailMetaItem}>
                <dt className="type-label-sm muted">{t("matchDetail.archiveStatusLabel")}</dt>
                <dd className="type-body-sm">{t("matchDetail.listedVerified")}</dd>
              </div>
            </dl>

            <div className={styles.privacyFootnote}>
              <Icon name="info" size={18} style={{ color: "var(--color-primary)" }} />
              <span className="type-body-sm muted">
                {t("matchDetail.publicPrivacyFootnote")}
              </span>
            </div>
          </article>

          {/* Column 2: Owner In-Memory Reference Query or Context Unavailable */}
          <article className={styles.comparePanelCard} aria-labelledby="reference-query-card-title">
            {querySnapshot ? (
              <>
                <div className={styles.inlineMeta}>
                  <span id="reference-query-card-title" className="type-label-lg">
                    {querySnapshot.source === "report" ? t("matchDetail.yourSavedReport") : t("matchDetail.yourRefQuery")}
                  </span>
                  <StatusBadge
                    label={
                      querySnapshot.source === "report" && querySnapshot.report
                        ? `${shortRef("RPT", querySnapshot.report.publicId)} · ${querySnapshot.mode}`
                        : t("matchDetail.inMemoryTag", { mode: querySnapshot.mode })
                    }
                    tone="sage"
                  />
                </div>

                {querySnapshot.source === "adhoc" ? (
                  <>
                    {querySnapshot.queryImage && (
                      <ImagePreview
                        file={querySnapshot.queryImage}
                        alt={t("matchDetail.transientPhotoAlt", { name: querySnapshot.queryImage.name })}
                        aspectRatio="4/3"
                        recognitionFrame
                        caption={t("matchDetail.transientCaption", { name: querySnapshot.queryImage.name })}
                      />
                    )}

                    <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                      <span className="type-label-sm muted">{t("matchDetail.enteredDescHeading")}</span>
                      {querySnapshot.queryText.trim() ? (
                        <blockquote className={styles.queryQuoteBox}>
                          <p className={["type-body-md", styles.wrapText].join(" ")}>
                            {querySnapshot.queryText}
                          </p>
                        </blockquote>
                      ) : (
                        <p className="type-body-sm muted">
                          {t("matchDetail.photoOnlyNote")}
                        </p>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    {querySnapshot.reportPreviewUrl && (
                      <ImagePreview
                        src={querySnapshot.reportPreviewUrl}
                        alt={t("matchDetail.savedReportPhotoAlt")}
                        aspectRatio="4/3"
                        recognitionFrame
                        caption={t("matchDetail.savedReportPhotoCaption")}
                      />
                    )}
                    {querySnapshot.report && (
                      <div className={styles.headerBlock} style={{ gap: "var(--space-sm)" }}>
                        <span className="type-label-sm muted">{t("matchDetail.savedReportAttrsHeading")}</span>
                        {querySnapshot.report.descriptionEn && (
                          <p className={["type-body-md", styles.wrapText].join(" ")}>
                            {querySnapshot.report.descriptionEn}
                          </p>
                        )}
                        {querySnapshot.report.descriptionMl && (
                          <p lang="ml" className={["type-body-md muted", styles.wrapText].join(" ")}>
                            {querySnapshot.report.descriptionMl}
                          </p>
                        )}
                        <span className="type-body-sm muted">
                          {t("matchDetail.lostWindow", {
                            range: localizedDateRange(querySnapshot.report.lostFrom, querySnapshot.report.lostUntil, locale, t),
                          })}
                        </span>
                      </div>
                    )}
                  </>
                )}

                {comparisonCues.length > 0 && (
                  <div className={styles.cuesBox}>
                    <span className="type-label-sm">{t("matchDetail.comparisonNotesHeading")}</span>
                    <ul className={styles.cuesList}>
                      {comparisonCues.map((cue) => (
                        <li key={cue} className="type-body-sm muted">
                          {cue}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className={styles.privacyFootnote}>
                  <Icon name="shield-check" size={18} style={{ color: "var(--color-primary)" }} />
                  <span className="type-body-sm muted">
                    {t("matchDetail.similarityFootnote")}
                  </span>
                </div>
              </>
            ) : (
              <div className={styles.missingContextBox}>
                <StatusBadge label={t("matchDetail.directViewBadge")} tone="neutral" icon="info" />
                <h2 id="reference-query-card-title" className="type-title-lg">
                  {t("matchDetail.missingContextTitle")}
                </h2>
                <p className="type-body-md muted">
                  {t("matchDetail.missingContextBody1")}
                </p>
                <p className="type-body-sm muted">
                  {t("matchDetail.missingContextBody2")}
                </p>
                <div className={styles.unavailableActions}>
                  <RouterLinkButton to="/search" variant="secondary" size="sm">
                    {t("owner.dash.openSearch")}
                  </RouterLinkButton>
                  <RouterLinkButton to="/owner/reports" variant="tertiary" size="sm">
                    {t("route.ownerReports")}
                  </RouterLinkButton>
                </div>
              </div>
            )}
          </article>
        </div>
      </section>

      {/* Multi-Candidate Selection Comparison (when 2-3 candidates returned in memory) */}
      {searchResponse && searchResponse.results.length >= 2 && (
        <CandidateComparisonPanel
          results={searchResponse.results}
          selectedCompareIds={selectedCompareIds}
          unavailableItemIds={unavailableItemIds}
          liveCatalogById={liveCatalogById}
          currentItemId={detail.publicId}
          onToggleCandidate={toggleCompareCandidate}
          onSelectAll={() => setCompareSelection(searchResponse.results.map((r) => r.itemId))}
          onClearAll={() => setCompareSelection([])}
        />
      )}

      {/* Human Ownership Verification Reminder & Claim Entry CTA */}
      <section className={styles.claimEntryBanner} aria-labelledby="ownership-verification-heading">
        <div className={styles.claimEntryLead}>
          <span className={styles.claimShieldTile} aria-hidden="true">
            <Icon name="shield-check" size={22} />
          </span>
          <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
            <h2 id="ownership-verification-heading" className="type-title-lg">
              {t("matchDetail.bannerTitle")}
            </h2>
            <p className="type-body-sm muted" style={{ maxWidth: "66ch" }}>
              {t("matchDetail.bannerDesc")}
            </p>
          </div>
        </div>

        <div className={styles.claimEntryActions}>
          <RouterLinkButton to={backToSearchHref} variant="secondary">
            {hasActiveSearchResults ? t("matchDetail.backToMatches") : t("matchDetail.backToSearch")}
          </RouterLinkButton>
          <RouterLinkButton
            to={`/owner/claims/new?item=${detail.publicId}`}
            variant="primary"
            rightIcon={<Icon name="chevron-right" size={18} />}
          >
            {t("matchDetail.startOwnershipClaim")}
          </RouterLinkButton>
        </div>
      </section>
    </div>
  );
}
