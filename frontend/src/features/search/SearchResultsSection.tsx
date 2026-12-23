import { useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import type { CatalogItemDetail } from "../../api/catalogApi";
import type { MatchingSearchResponse } from "../../api/matchingApi";
import type { CategoryItem, LostLocationOption } from "../../api/ownerReportsApi";
import { Alert, Button, Icon, ItemCard, NoMatchState, StatusBadge } from "../../components";
import { localizedCategoryTitle, localizedDateRange, useI18n } from "../../i18n";
import { shortRef } from "../owner/reportPresentation";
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
  const { locale, t, tp, formatNumber } = useI18n();
  const [compareOpen, setCompareOpen] = useState(false);

  const effectiveLocationNames = response.effectiveFilters.locationIds.map((id) => {
    const match = locations.find((loc) => loc.publicId === id);
    return match ? match.label : shortRef("RPT", id).replace("RPT-", "LOC-");
  });

  const queryContextSummary = querySnapshot
    ? querySnapshot.source === "report" && querySnapshot.report
      ? t("search.loadingScopeReport", { ref: shortRef("RPT", querySnapshot.report.publicId) })
      : querySnapshot.queryText.trim()
        ? `"${querySnapshot.queryText.trim()}"`
        : querySnapshot.queryImage
          ? t("search.results.photoPrefix", { name: querySnapshot.queryImage.name })
          : null
    : null;

  const effectiveFiltersBlock = (
    <div className={styles.effectiveFiltersBox} aria-label={t("search.results.filtersAria")}>
      <span className="type-label-sm muted">{t("search.results.appliedScope")}</span>
      <StatusBadge
        label={tp("search.results.locCount", "search.results.locCountPlural", effectiveLocationNames.length, {
          count: formatNumber(effectiveLocationNames.length),
          names: effectiveLocationNames.join(", "),
        })}
        tone="neutral"
        icon="map-pin"
      />
      {response.effectiveFilters.categoryId && (
        <StatusBadge
          label={formatCategoryDisplay(response.effectiveFilters.categoryId, categories, locale)}
          tone="neutral"
          icon="layers"
        />
      )}
      <StatusBadge
        label={
          response.effectiveFilters.foundFrom || response.effectiveFilters.foundUntil
            ? response.effectiveFilters.includeUnknownDates
              ? t("search.results.unknownDatesAdded", {
                  range: localizedDateRange(
                    response.effectiveFilters.foundFrom,
                    response.effectiveFilters.foundUntil,
                    locale,
                    t,
                  ),
                })
              : localizedDateRange(
                  response.effectiveFilters.foundFrom,
                  response.effectiveFilters.foundUntil,
                  locale,
                  t,
                )
            : response.effectiveFilters.includeUnknownDates
              ? t("search.results.allDatesUnknown")
              : t("search.results.knownDatesOnly")
        }
        tone="neutral"
        icon="clock"
      />
      {response.effectiveFilters.expanded && <StatusBadge label={t("search.results.expandedBadge")} tone="info" />}
      {response.effectiveFilters.reportId && (
        <StatusBadge
          label={t("search.results.savedReportBadge", { ref: shortRef("RPT", response.effectiveFilters.reportId) })}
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
          eyebrow={t("search.results.noMatchEyebrow", { mode: response.mode.toUpperCase() })}
          heading={t("state.noMatchHeading")}
          description={t("state.noMatchDescription")}
          suggestions={[]}
          actions={
            <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: "var(--space-lg)" }}>
              <div className={styles.noMatchSuggestions}>
                <button type="button" onClick={onRefineText} className={styles.actionButtonTile}>
                  <Icon name="notes" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">{t("search.results.noMatchTip1Title")}</span>
                    <span className="type-body-sm muted">
                      {t("search.results.noMatchTip1Desc")}
                    </span>
                  </span>
                </button>

                <button type="button" onClick={onTryPhoto} className={styles.actionButtonTile}>
                  <Icon name="photo" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">{t("search.results.noMatchTip2Title")}</span>
                    <span className="type-body-sm muted">
                      {t("search.results.noMatchTip2Desc")}
                    </span>
                  </span>
                </button>

                <button type="button" onClick={onFocusFilters} className={styles.actionButtonTile}>
                  <Icon name="layers" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">{t("search.results.noMatchTip3Title")}</span>
                    <span className="type-body-sm muted">
                      {t("search.results.noMatchTip3Desc")}
                    </span>
                  </span>
                </button>

                <Link to="/owner/reports/new" className={styles.actionButtonTile}>
                  <Icon name="plus" size={20} style={{ color: "var(--color-primary)" }} />
                  <span style={{ display: "flex", flexDirection: "column", gap: "var(--space-xs)" }}>
                    <span className="type-title-md">{t("search.results.noMatchTip4Title")}</span>
                    <span className="type-body-sm muted">
                      {t("search.results.noMatchTip4Desc")}
                    </span>
                  </span>
                </Link>
              </div>

              <div className={styles.inlineMeta}>
                <button type="button" onClick={onRefineText} className={styles.textBtnLink}>
                  {t("search.results.returnToSearch")}
                </button>
                <RouterLinkButton to="/owner/reports/new" variant="primary">
                  {t("search.results.createReport")}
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
            {t("search.results.policyEyebrow", {
              mode: response.mode.toUpperCase(),
              version: response.policyVersion,
            })}
          </span>
          <h2 id="search-results-heading" className="type-headline-md">
            {t("search.results.heading")}
          </h2>
          {queryContextSummary && (
            <p className={["type-body-sm muted", styles.wrapText].join(" ")}>
              {t("search.results.activeQuery")} <strong>{queryContextSummary}</strong>
            </p>
          )}
        </div>

        <span className="type-mono-sm muted">
          {tp("search.results.matchCount", "search.results.matchCountPlural", response.resultCount, {
            count: formatNumber(response.resultCount),
          })}
        </span>
      </div>

      <div className={styles.resultsToolbarRow}>
        <div className={styles.resultsActionsGroup}>
          <button type="button" onClick={onRefineText} className={styles.textBtnLink}>
            {t("search.results.refineQuery")}
          </button>
          <button type="button" onClick={onFocusFilters} className={styles.textBtnLink}>
            {t("search.results.adjustFilters")}
          </button>
          {onClearResults && (
            <button type="button" onClick={onClearResults} className={styles.textBtnLink}>
              {t("search.results.clearResults")}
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
              ? t("search.results.hideComparison")
              : t("search.results.compareCount", { count: formatNumber(selectedCompareIds.length) })}
          </Button>
        )}
      </div>

      <div className={styles.resultsBanner} role="note">
        <div style={{ display: "flex", alignItems: "center", gap: "var(--space-sm)" }}>
          <Icon name="info" size={18} />
          <span className="type-body-sm">
            {t("search.results.disclaimer")}
          </span>
        </div>
        <span className="type-mono-sm">{t("search.results.maxResultsBadge")}</span>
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
          const catTitle = localizedCategoryTitle(category, locale);
          const catText = category.nameMl
            ? `${category.nameEn} · ${category.nameMl}`
            : category.nameEn;
          const rawEn = (live ? live.descriptionEn : item.descriptionEn).trim();
          const rawMl = (live ? live.descriptionMl : item.descriptionMl).trim();
          const primaryDesc = locale === "ml" ? rawMl || rawEn : rawEn || rawMl;
          const secondaryDesc = locale === "ml" ? (rawMl && rawEn ? rawEn : "") : (rawEn && rawMl ? rawMl : "");
          const locationLabel = live?.location.label ?? item.locationLabel;
          const previewSrc = (live ? live.previews[0] : item.previews[0]) ?? null;
          const rankText = t("search.results.rankOf", {
            rank: formatNumber(idx + 1),
            total: formatNumber(response.results.length),
          });
          const isCompared = selectedCompareIds.includes(item.itemId);

          if (isUnavailable) {
            return (
              <ItemCard
                key={item.itemId}
                className={styles.resultCardReveal}
                style={{ "--result-index": idx } as CSSProperties}
                referenceCode={shortRef("ITM", item.itemId)}
                categoryLabel={catText}
                title={catTitle}
                headingAs="h3"
                description={t("matchDetail.unavailableDefault")}
                locationLabel={t("search.results.removedFromCatalog")}
                imageSrc={null}
                statusLabel={t("search.results.rankUnavailable", { rank: rankText })}
                statusTone="warning"
                actions={
                  <Button type="button" variant="secondary" size="sm" disabled>
                    {t("search.results.noLongerAvailable")}
                  </Button>
                }
              />
            );
          }

          return (
            <ItemCard
              key={item.itemId}
              className={styles.resultCardReveal}
              style={{ "--result-index": idx } as CSSProperties}
              referenceCode={shortRef("ITM", item.itemId)}
              categoryLabel={catText}
              title={catTitle}
              headingAs="h3"
              description={secondaryDesc ? `${primaryDesc} — ${secondaryDesc}` : primaryDesc}
              locationLabel={t("search.results.loggedInCustody", { loc: locationLabel })}
              imageSrc={previewSrc}
              imageAlt={t("search.results.imageAlt", { cat: catTitle, desc: primaryDesc })}
              statusLabel={t("search.results.rankCustody", { rank: rankText })}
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
                      <span>{t("search.results.compare")}</span>
                    </label>
                  )}
                  <RouterLinkButton
                    to={`/search/match/${item.itemId}`}
                    variant={idx === 0 ? "primary" : "secondary"}
                    size="sm"
                  >
                    {t("search.results.inspectAndClaim")}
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
