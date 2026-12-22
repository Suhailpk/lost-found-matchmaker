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
import { formatDateRange, shortRef } from "../features/owner/reportPresentation";
import { RouterLinkButton } from "../features/owner/RouterLinkButton";
import { CandidateComparisonPanel } from "../features/search/CandidateComparisonPanel";
import { PublicImageGallery } from "../features/search/PublicImageGallery";
import { useSearchSession } from "../features/search/SearchSessionContext";
import styles from "../features/search/search.module.css";

export function MatchDetailPage() {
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
      setError(new CatalogApiError(400, "invalid_id", ITEM_UNAVAILABLE_MESSAGE));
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
          new CatalogApiError(0, "network", "Unable to verify current archive availability. Check your connection."),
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
  const refBadge = isValidUuid(itemId) ? shortRef("ITM", itemId) : "INVALID REF";

  if (loading) {
    return (
      <div className={styles.page} aria-label="Loading item details">
        <div className={styles.detailTopBar}>
          <Link to={backToSearchHref} className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>Back to possible matches</span>
          </Link>
          <span className="type-mono-sm muted">{refBadge}</span>
        </div>
        <div className={styles.loadingPanel}>
          <LoadingSpinner label="Verifying live public catalog availability..." />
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
            <span>{hasActiveSearchResults ? "Back to possible matches" : "Go to AI search"}</span>
          </Link>
          <span className="type-mono-sm muted">{refBadge}</span>
        </div>

        {isUnavailable ? (
          <section className={styles.unavailableCard} aria-labelledby="item-unavailable-heading">
            <StatusBadge label="Unavailable in catalog" tone="warning" icon="alert-circle" />
            <h1 id="item-unavailable-heading" className="type-headline-md">
              {ITEM_UNAVAILABLE_MESSAGE}
            </h1>
            <p className="type-body-md muted" style={{ maxWidth: "56ch" }}>
              Items leave the public archive when claimed, withdrawn, returned to their owner, or when publication eligibility changes. Claim submission is disabled for unavailable records.
            </p>
            <div className={styles.unavailableActions}>
              <RouterLinkButton to={backToSearchHref} variant="primary">
                {hasActiveSearchResults ? "Return to search results" : "Run a new AI search"}
              </RouterLinkButton>
              <RouterLinkButton to="/owner/reports" variant="secondary">
                My lost reports
              </RouterLinkButton>
            </div>
          </section>
        ) : (
          <ErrorState
            eyebrow="Archive Check Failed"
            title="Could not verify live item availability"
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
  const categoryText = detail.category.nameMl
    ? `${detail.category.nameEn} · ${detail.category.nameMl}`
    : detail.category.nameEn;

  const livePreviews = detail.previews;
  const rankLabel =
    rankIdx >= 0 && searchResponse
      ? `Possible Match ${rankIdx + 1} of ${searchResponse.results.length} · ${shortRef("ITM", detail.publicId)}`
      : `Public Archive Item · ${shortRef("ITM", detail.publicId)}`;

  // Factual attribute cues (never AI confidence percentages)
  const comparisonCues: string[] = [];
  if (querySnapshot) {
    if (querySnapshot.source === "adhoc") {
      comparisonCues.push(
        querySnapshot.queryImage
          ? livePreviews.length > 0
            ? "Public item preview and your temporary query photograph are displayed side by side for visual inspection."
            : "You uploaded a reference photograph, but this item has no public photo preview available."
          : "Text-only query compared against reviewed public English and Malayalam attributes.",
      );
      if (querySnapshot.categoryId) {
        const matchesCat = querySnapshot.categoryId === detail.category.publicId;
        comparisonCues.push(
          matchesCat
            ? `Category matches your filter (${detail.category.nameEn}).`
            : `Item belongs to ${detail.category.nameEn}, differing from your category filter.`,
        );
      }
      if (querySnapshot.locationLabels.length > 0) {
        comparisonCues.push(
          `Found zone "${detail.location.label}" checked within selected zone scope (${querySnapshot.locationLabels.join(", ")}).`,
        );
      }
    } else if (querySnapshot.report) {
      comparisonCues.push(
        querySnapshot.report.category === detail.category.publicId
          ? `Matches the category recorded on report ${shortRef("RPT", querySnapshot.report.publicId)} (${detail.category.nameEn}).`
          : `Item category (${detail.category.nameEn}) differs from saved report ${shortRef("RPT", querySnapshot.report.publicId)}.`,
      );
      comparisonCues.push(
        querySnapshot.reportPreviewUrl && livePreviews.length > 0
          ? "Saved private report photo and public item preview are displayed side by side."
          : "Compared using reviewed public text attributes and eligible report scope.",
      );
    }
  }

  return (
    <div className={styles.page}>
      <div className={styles.detailTopBar}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "var(--space-md)" }}>
          <Link to={backToSearchHref} className={styles.backLink}>
            <Icon name="chevron-left" size={18} />
            <span>{hasActiveSearchResults ? "Back to possible matches" : "Go to AI search"}</span>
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
          Refresh live status
        </Button>
      </div>

      {searchResponse && searchResponse.results.length > 1 && (
        <nav aria-label="Switch between returned candidates" className={styles.candidateSwitcherBar}>
          <span className="type-label-sm muted">Ranked candidates:</span>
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
                  #{index + 1} · {shortRef("ITM", cand.itemId)}
                </span>
                {unavailable && <span>(Unavailable)</span>}
              </Link>
            );
          })}
        </nav>
      )}

      {revokedNotice && (
        <Alert tone="warning" title="A public preview image could not be displayed">
          A photo preview for this item returned unavailable or was recently revoked. Public text details remain verified from the live catalog.
        </Alert>
      )}

      {/* Side-by-Side Comparison Section (Stitch match_detail_comparison_desktop / mobile) */}
      <section className={styles.comparisonSurface} aria-labelledby="compare-detail-heading">
        <div className={styles.comparisonHeader}>
          <div className={styles.inlineMeta}>
            <h1 id="compare-detail-heading" className="type-headline-md">
              {querySnapshot ? "Compare recovered item with your query" : "Public recovered item details"}
            </h1>
            <StatusBadge label="Eligible for claim" tone="success" icon="check-circle" />
          </div>
          <p className="type-body-md muted">
            {querySnapshot
              ? "Review live public attributes alongside your current session reference before choosing to submit a claim."
              : "Live verified public record from the archive catalog."}
          </p>
        </div>

        <div className={styles.comparisonColumns}>
          {/* Column 1: Live Authoritative Recovered Archive Item */}
          <article className={styles.comparePanelCard} aria-labelledby="archive-item-card-title">
            <div className={styles.inlineMeta}>
              <span className="type-label-lg" style={{ color: "var(--color-primary)" }}>
                Recovered archive item
              </span>
              <span className={styles.monoChip}>{shortRef("ITM", detail.publicId)}</span>
            </div>

            <PublicImageGallery
              previews={livePreviews}
              itemTitle={detail.category.nameEn}
              descriptionSummary={primaryDesc}
              onPreviewRevoked={() => setRevokedNotice(true)}
            />

            <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
              <h2 id="archive-item-card-title" className="type-title-lg">
                {detail.category.nameEn}
              </h2>
              <p className={["type-body-md", styles.wrapText].join(" ")}>
                {detail.descriptionEn.trim() || "No English reviewed summary available."}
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
                <dt className="type-label-sm muted">Category</dt>
                <dd className={["type-body-sm", styles.wrapText].join(" ")}>{categoryText}</dd>
              </div>
              <div className={styles.detailMetaItem}>
                <dt className="type-label-sm muted">Approximate found zone</dt>
                <dd className={["type-body-sm", styles.wrapText].join(" ")}>{detail.location.label}</dd>
              </div>
              <div className={styles.detailMetaItem}>
                <dt className="type-label-sm muted">Archive status</dt>
                <dd className="type-body-sm">Listed &amp; verified available</dd>
              </div>
            </dl>

            <div className={styles.privacyFootnote}>
              <Icon name="info" size={18} style={{ color: "var(--color-primary)" }} />
              <span className="type-body-sm muted">
                Exact storage location, recovery date, staff verification notes, and claimant identities are never displayed publicly.
              </span>
            </div>
          </article>

          {/* Column 2: Owner In-Memory Reference Query or Context Unavailable */}
          <article className={styles.comparePanelCard} aria-labelledby="reference-query-card-title">
            {querySnapshot ? (
              <>
                <div className={styles.inlineMeta}>
                  <span id="reference-query-card-title" className="type-label-lg">
                    {querySnapshot.source === "report" ? "Your saved lost report" : "Your reference query"}
                  </span>
                  <StatusBadge
                    label={
                      querySnapshot.source === "report" && querySnapshot.report
                        ? `${shortRef("RPT", querySnapshot.report.publicId)} · ${querySnapshot.mode}`
                        : `In-memory · ${querySnapshot.mode}`
                    }
                    tone="sage"
                  />
                </div>

                {querySnapshot.source === "adhoc" ? (
                  <>
                    {querySnapshot.queryImage && (
                      <ImagePreview
                        file={querySnapshot.queryImage}
                        alt={`Transient query photograph ${querySnapshot.queryImage.name}`}
                        aspectRatio="4/3"
                        recognitionFrame
                        caption={`Transient file (${querySnapshot.queryImage.name}) — cleared automatically when session ends.`}
                      />
                    )}

                    <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                      <span className="type-label-sm muted">YOUR ENTERED DESCRIPTION</span>
                      {querySnapshot.queryText.trim() ? (
                        <blockquote className={styles.queryQuoteBox}>
                          <p className={["type-body-md", styles.wrapText].join(" ")}>
                            {querySnapshot.queryText}
                          </p>
                        </blockquote>
                      ) : (
                        <p className="type-body-sm muted">
                          Photo-only search submitted without text description.
                        </p>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    {querySnapshot.reportPreviewUrl && (
                      <ImagePreview
                        src={querySnapshot.reportPreviewUrl}
                        alt="Private reference photograph attached to your saved lost report"
                        aspectRatio="4/3"
                        recognitionFrame
                        caption="Private photo from your saved lost report"
                      />
                    )}
                    {querySnapshot.report && (
                      <div className={styles.headerBlock} style={{ gap: "var(--space-sm)" }}>
                        <span className="type-label-sm muted">SAVED REPORT ATTRIBUTES</span>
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
                          Lost window: {formatDateRange(querySnapshot.report.lostFrom, querySnapshot.report.lostUntil)}
                        </span>
                      </div>
                    )}
                  </>
                )}

                {comparisonCues.length > 0 && (
                  <div className={styles.cuesBox}>
                    <span className="type-label-sm">Side-by-side comparison notes</span>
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
                    Visual or text similarity does not prove ownership and no independent confidence percentage is calculated here.
                  </span>
                </div>
              </>
            ) : (
              <div className={styles.missingContextBox}>
                <StatusBadge label="Direct or refreshed view" tone="neutral" icon="info" />
                <h2 id="reference-query-card-title" className="type-title-lg">
                  Comparison context unavailable
                </h2>
                <p className="type-body-md muted">
                  Your search descriptions and uploaded reference photographs stay strictly in memory for privacy and are cleared on page refresh, direct links, or sign-out.
                </p>
                <p className="type-body-sm muted">
                  The recovered item details shown alongside are live from the archive catalog. Return to AI search if you want to compare side by side again.
                </p>
                <div className={styles.unavailableActions}>
                  <RouterLinkButton to="/search" variant="secondary" size="sm">
                    Open AI search
                  </RouterLinkButton>
                  <RouterLinkButton to="/owner/reports" variant="tertiary" size="sm">
                    My lost reports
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
              Possible match — staff verify ownership
            </h2>
            <p className="type-body-sm muted" style={{ maxWidth: "66ch" }}>
              AI matching only suggests candidate records and does not confirm ownership. Starting a claim requires submitting private distinguishing evidence, which authorized staff verify independently before approval and release. Viewing or comparing this page never submits a claim automatically.
            </p>
          </div>
        </div>

        <div className={styles.claimEntryActions}>
          <RouterLinkButton to={backToSearchHref} variant="secondary">
            {hasActiveSearchResults ? "Back to possible matches" : "Back to search"}
          </RouterLinkButton>
          <RouterLinkButton
            to={`/owner/claims/new?item=${detail.publicId}`}
            variant="primary"
            rightIcon={<Icon name="chevron-right" size={18} />}
          >
            Start ownership claim
          </RouterLinkButton>
        </div>
      </section>
    </div>
  );
}
