import { useState } from "react";
import { Link } from "react-router-dom";
import type { CatalogItemDetail } from "../../api/catalogApi";
import type { MatchingSearchResponse } from "../../api/matchingApi";
import type { CategoryItem, LostLocationOption } from "../../api/ownerReportsApi";
import { Alert, Button, Icon, ItemCard, NoMatchState, StatusBadge } from "../../components";
import { QUERY_COPY } from "../../tokens/designTokens";
import { formatDateRange, shortRef } from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import { CandidateComparisonPanel } from "./CandidateComparisonPanel";
import type { SearchQuerySnapshot } from "./SearchSessionContext";
import styles from "./search.module.css";
import { formatCategoryDisplay } from "./searchUtils";

export interface SearchResultsSectionProps {
  response: MatchingSearchResponse;
  categories: readonly CategoryItem[];
  locations: readonly LostLocationOption[];
  querySnapshot?: SearchQuerySnapshot | null;
  selectedCompareIds?: readonly string[];
  unavailableItemIds?: Readonly<Record<string, true>>;
  liveCatalogById?: Readonly<Record<string, CatalogItemDetail>>;
  onToggleCompare?: (itemId: string) => void;
  onSelectAllCompare?: () => void;
  onClearCompare?: () => void;
  onClearResults?: () => void;
  onRefineText: () => void;
  onTryPhoto: () => void;
  onFocusFilters: () => void;
}

export function SearchResultsSection({
  response,
  categories,
  locations,
  querySnapshot = null,
  selectedCompareIds = [],
  unavailableItemIds = {},
  liveCatalogById = {},
  onToggleCompare,
  onSelectAllCompare,
  onClearCompare,
  onClearResults,
  onRefineText,
  onTryPhoto,
  onFocusFilters,
}: SearchResultsSectionProps) {
  const [compareOpen, setCompareOpen] = useState(false);

  const effectiveLocationNames = response.effectiveFilters.locationIds.map((id) => {
    const match = locations.find((loc) => loc.publicId === id);
    return match ? match.label : shortRef("RPT", id).replace("RPT-", "LOC-");
  });

  const queryContextSummary = querySnapshot
    ? querySnapshot.source === "report" && querySnapshot.report
      ? `Saved report ${shortRef("RPT", querySnapshot.report.publicId)}`
      : querySnapshot.queryText.trim()
        ? `"${querySnapshot.queryText.trim()}"`
        : querySnapshot.queryImage
          ? `Photo: ${querySnapshot.queryImage.name}`
          : null
    : null;

  const effectiveFiltersBlock = (
    <div className={styles.effectiveFiltersBox} aria-label="Effective search filters">
      <span className="type-label-sm muted">Applied scope:</span>
      <StatusBadge
        label={`${effectiveLocationNames.length} location${effectiveLocationNames.length === 1 ? "" : "s"} (${effectiveLocationNames.join(", ")})`}
        tone="neutral"
        icon="map-pin"
      />
      {response.effectiveFilters.categoryId && (
        <StatusBadge
          label={formatCategoryDisplay(response.effectiveFilters.categoryId, categories)}
          tone="neutral"
          icon="layers"
        />
      )}
      <StatusBadge
        label={
          response.effectiveFilters.foundFrom || response.effectiveFilters.foundUntil
            ? `${formatDateRange(response.effectiveFilters.foundFrom, response.effectiveFilters.foundUntil)}${response.effectiveFilters.includeUnknownDates ? " (+ unknown dates)" : ""}`
            : response.effectiveFilters.includeUnknownDates
              ? "All dates (including unknown)"
              : "Known found dates only"
        }
        tone="neutral"
        icon="clock"
      />
      {response.effectiveFilters.expanded && <StatusBadge label="Expanded scope" tone="info" />}
      {response.effectiveFilters.reportId && (
        <StatusBadge
          label={`Saved report ${shortRef("RPT", response.effectiveFilters.reportId)}`}
          tone="sage"
          icon="notes"
        />
      )}
    </div>
  );

  if (response.status === "no_match") {
    return (
      <section className={styles.resultsSection} aria-labelledby="no-match-section-heading">
        {response.notices.map((notice) => (
          <Alert key={notice} tone="info">
            {notice}
          </Alert>
        ))}

        {effectiveFiltersBlock}

        <NoMatchState
          eyebrow={`Search Complete · ${response.mode.toUpperCase()} mode`}
          heading={QUERY_COPY.noCloseMatchHeading}
          description="None of the eligible items currently in custody closely matched your query. Newly recovered belongings are logged as custody intakes arrive."
          suggestions={[]}
          actions={
            <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: "var(--space-lg)" }}>
              <div className={styles.noMatchSuggestions}>
                <button type="button" onClick={onRefineText} className={styles.actionButtonTile}>
                  <Icon name="notes" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">Refine your description</span>
                    <span className="type-body-sm muted">
                      Try simpler color, material, brand, or Malayalam / Manglish words.
                    </span>
                  </span>
                </button>

                <button type="button" onClick={onTryPhoto} className={styles.actionButtonTile}>
                  <Icon name="photo" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">Try another reference photo</span>
                    <span className="type-body-sm muted">
                      Use a clearer single-item JPEG or PNG image.
                    </span>
                  </span>
                </button>

                <button type="button" onClick={onFocusFilters} className={styles.actionButtonTile}>
                  <Icon name="layers" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">Adjust zone or date filters</span>
                    <span className="type-body-sm muted">
                      Widen eligible locations or include unknown dates.
                    </span>
                  </span>
                </button>

                <Link to="/owner/reports/new" className={styles.actionButtonTile}>
                  <Icon name="plus" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">File a lost-item report</span>
                    <span className="type-body-sm muted">
                      Keep your details ready as new found items arrive.
                    </span>
                  </span>
                </Link>
              </div>

              <div className={styles.inlineMeta}>
                <button type="button" onClick={onRefineText} className={styles.textBtnLink}>
                  ← Return to search workspace
                </button>
                <RouterLinkButton to="/owner/reports/new" variant="primary">
                  Create lost report
                </RouterLinkButton>
              </div>
            </div>
          }
        />
      </section>
    );
  }

  return (
    <section className={styles.resultsSection} aria-labelledby="search-results-heading">
      <div className={styles.resultsHeader}>
        <div className={styles.headerBlock}>
          <span className={styles.eyebrow}>
            {response.mode.toUpperCase()} MATCHING · POLICY v{response.policyVersion}
          </span>
          <h2 id="search-results-heading" className="type-headline-md">
            Possible matches in custody
          </h2>
          {queryContextSummary && (
            <p className={["type-body-sm muted", styles.wrapText].join(" ")}>
              Active query: <strong>{queryContextSummary}</strong>
            </p>
          )}
        </div>

        <span className="type-mono-sm muted">
          {response.resultCount} POSSIBLE MATCH{response.resultCount === 1 ? "" : "ES"}
        </span>
      </div>

      <div className={styles.resultsToolbarRow}>
        <div className={styles.resultsActionsGroup}>
          <button type="button" onClick={onRefineText} className={styles.textBtnLink}>
            ← Refine search query
          </button>
          <button type="button" onClick={onFocusFilters} className={styles.textBtnLink}>
            Adjust filters
          </button>
          {onClearResults && (
            <button type="button" onClick={onClearResults} className={styles.textBtnLink}>
              Clear results
            </button>
          )}
        </div>

        {response.results.length >= 2 && onToggleCompare && (
          <Button
            type="button"
            variant={compareOpen ? "primary" : "secondary"}
            size="sm"
            onClick={() => setCompareOpen((v) => !v)}
          >
            {compareOpen
              ? "Hide side-by-side comparison"
              : `Compare candidates (${selectedCompareIds.length} selected)`}
          </Button>
        )}
      </div>

      <div className={styles.resultsBanner} role="note">
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-sm)" }}>
          <Icon name="info" size={18} />
          <span className="type-body-sm">
            AI suggests up to three possible matches, not proof of ownership. Staff verify ownership before releasing an item.
          </span>
        </div>
        <span className="type-mono-sm">MAX 3 RESULTS</span>
      </div>

      {response.notices.map((notice) => (
        <Alert key={notice} tone="info">
          {notice}
        </Alert>
      ))}

      {effectiveFiltersBlock}

      <div className={styles.resultsGrid}>
        {response.results.map((item, idx) => {
          const isUnavailable = Boolean(unavailableItemIds[item.itemId]);
          const live = liveCatalogById[item.itemId];
          const category = live?.category ?? item.category;
          const catText = category.nameMl
            ? `${category.nameEn} · ${category.nameMl}`
            : category.nameEn;
          const rawEn = (live ? live.descriptionEn : item.descriptionEn).trim();
          const rawMl = (live ? live.descriptionMl : item.descriptionMl).trim();
          const primaryDesc = rawEn || rawMl;
          const secondaryMl = rawEn && rawMl ? rawMl : "";
          const locationLabel = live?.location.label ?? item.locationLabel;
          const previewSrc = (live ? live.previews[0] : item.previews[0]) ?? null;
          const rankText = `Result ${idx + 1} of ${response.results.length}`;
          const isCompared = selectedCompareIds.includes(item.itemId);

          if (isUnavailable) {
            return (
              <ItemCard
                key={item.itemId}
                referenceCode={shortRef("ITM", item.itemId)}
                categoryLabel={catText}
                title={category.nameEn}
                headingAs="h3"
                description="This item is no longer available in the public archive."
                locationLabel="Removed from public catalog"
                imageSrc={null}
                statusLabel={`${rankText} · Unavailable`}
                statusTone="warning"
                actions={
                  <Button type="button" variant="secondary" size="sm" disabled>
                    No longer available
                  </Button>
                }
              />
            );
          }

          return (
            <ItemCard
              key={item.itemId}
              referenceCode={shortRef("ITM", item.itemId)}
              categoryLabel={catText}
              title={category.nameEn}
              headingAs="h3"
              description={secondaryMl ? `${primaryDesc} — ${secondaryMl}` : primaryDesc}
              locationLabel={`${locationLabel} • Logged in custody`}
              imageSrc={previewSrc}
              imageAlt={`Public preview of ${category.nameEn}: ${primaryDesc}`}
              statusLabel={`${rankText} · In custody`}
              statusTone="sage"
              actions={
                <div className={styles.cardActionRow}>
                  {response.results.length >= 2 && onToggleCompare && (
                    <label className={styles.compareToggleLabel}>
                      <input
                        type="checkbox"
                        checked={isCompared}
                        onChange={() => onToggleCompare(item.itemId)}
                      />
                      <span>Compare</span>
                    </label>
                  )}
                  <RouterLinkButton
                    to={`/search/match/${item.itemId}`}
                    variant={idx === 0 ? "primary" : "secondary"}
                    size="sm"
                  >
                    Inspect &amp; claim
                  </RouterLinkButton>
                </div>
              }
            />
          );
        })}
      </div>

      {compareOpen && response.results.length >= 2 && onToggleCompare && onSelectAllCompare && onClearCompare && (
        <CandidateComparisonPanel
          results={response.results}
          selectedCompareIds={selectedCompareIds}
          unavailableItemIds={unavailableItemIds}
          liveCatalogById={liveCatalogById}
          onToggleCandidate={onToggleCompare}
          onSelectAll={onSelectAllCompare}
          onClearAll={onClearCompare}
        />
      )}
    </section>
  );
}
