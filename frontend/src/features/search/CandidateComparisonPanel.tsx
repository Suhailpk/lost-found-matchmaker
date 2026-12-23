import type { CatalogItemDetail } from "../../api/catalogApi";
import type { MatchingResultItem } from "../../api/matchingApi";
import { Checkbox, ImagePreview, StatusBadge } from "../../components";
import { localizedCategoryTitle, useI18n } from "../../i18n";
import { shortRef } from "../owner/reportPresentation";
import { RouterLinkButton } from "../owner/RouterLinkButton";
import styles from "./search.module.css";

export interface CandidateComparisonPanelProps {
  results: readonly MatchingResultItem[];
  selectedCompareIds: readonly string[];
  unavailableItemIds: Readonly<Record<string, true>>;
  liveCatalogById: Readonly<Record<string, CatalogItemDetail>>;
  currentItemId?: string;
  onToggleCandidate: (itemId: string) => void;
  onSelectAll: () => void;
  onClearAll: () => void;
}

export function CandidateComparisonPanel({
  results,
  selectedCompareIds,
  unavailableItemIds,
  liveCatalogById,
  currentItemId,
  onToggleCandidate,
  onSelectAll,
  onClearAll,
}: CandidateComparisonPanelProps) {
  const { locale, t, formatNumber } = useI18n();
  if (results.length < 2) return null;

  const visibleCandidates = results
    .map((cand, index) => ({ cand, rank: index + 1 }))
    .filter(({ cand }) => selectedCompareIds.includes(cand.itemId));

  return (
    <section
      className={styles.compareMatrixPanel}
      aria-labelledby="candidate-compare-heading"
    >
      <div className={styles.inlineMeta}>
        <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
          <span className={styles.eyebrow}>{t("compare.eyebrow")}</span>
          <h2 id="candidate-compare-heading" className="type-title-lg">
            {t("compare.heading")}
          </h2>
          <p className="type-body-sm muted">
            {t("compare.desc", { count: formatNumber(results.length) })}
          </p>
        </div>

        <div className={styles.compareBatchActions}>
          <button type="button" className={styles.textBtnLink} onClick={onSelectAll}>
            {t("compare.selectAll")}
          </button>
          <button type="button" className={styles.textBtnLink} onClick={onClearAll}>
            {t("compare.clearSelection")}
          </button>
        </div>
      </div>

      <div className={styles.compareCheckStrip} role="group" aria-label={t("compare.groupAria")}>
        {results.map((cand, index) => {
          const unavailable = Boolean(unavailableItemIds[cand.itemId]);
          const checked = selectedCompareIds.includes(cand.itemId) && !unavailable;
          const live = liveCatalogById[cand.itemId];
          const categoryName = localizedCategoryTitle(live?.category ?? cand.category, locale);

          return (
            <div key={cand.itemId} className={styles.compareCheckChip}>
              <Checkbox
                label={t("compare.checkboxLabel", {
                  index: formatNumber(index + 1),
                  ref: shortRef("ITM", cand.itemId),
                  cat: categoryName,
                })}
                description={unavailable ? t("compare.noLongerAvailable") : undefined}
                checked={checked}
                disabled={unavailable}
                onChange={() => onToggleCandidate(cand.itemId)}
              />
            </div>
          );
        })}
      </div>

      {visibleCandidates.length === 0 ? (
        <p className="type-body-sm muted">
          {t("compare.emptyPrompt")}
        </p>
      ) : (
        <div
          className={styles.compareCardsGrid}
          data-count={visibleCandidates.length}
        >
          {visibleCandidates.map(({ cand, rank }) => {
            const live = liveCatalogById[cand.itemId];
            const unavailable = Boolean(unavailableItemIds[cand.itemId]);
            const category = live?.category ?? cand.category;
            const categoryTitle = localizedCategoryTitle(category, locale);
            const descriptionEn = (live ? live.descriptionEn : cand.descriptionEn).trim();
            const descriptionMl = (live ? live.descriptionMl : cand.descriptionMl).trim();
            const locationLabel = live?.location.label ?? cand.locationLabel;
            const previewUrl = (live ? live.previews[0] : cand.previews[0]) ?? null;
            const isCurrent = cand.itemId === currentItemId;

            return (
              <article
                key={cand.itemId}
                className={[
                  styles.compareColCard,
                  isCurrent ? styles.compareColCurrent : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
              >
                <div className={styles.inlineMeta}>
                  <span className="type-mono-sm">
                    {t("search.results.rankOf", {
                      rank: formatNumber(rank),
                      total: formatNumber(results.length),
                    })}{" "}
                    · {shortRef("ITM", cand.itemId)}
                  </span>
                  {unavailable ? (
                    <StatusBadge label={t("compare.unavailableBadge")} tone="warning" icon="alert-circle" />
                  ) : isCurrent ? (
                    <StatusBadge label={t("compare.viewingNow")} tone="info" icon="check-circle" />
                  ) : (
                    <StatusBadge label={t("compare.inCustody")} tone="sage" />
                  )}
                </div>

                {!unavailable ? (
                  <>
                    <ImagePreview
                      src={previewUrl}
                      alt={t("compare.previewAlt", { cat: categoryTitle })}
                      aspectRatio="4/3"
                      loading="lazy"
                      fallbackLabel={t("compare.previewOmitted")}
                    />
                    <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                      <span className="type-label-sm muted">
                        {category.nameMl ? `${category.nameEn} · ${category.nameMl}` : category.nameEn}
                      </span>
                      <p className={["type-body-sm", styles.wrapText].join(" ")}>
                        {descriptionEn || t("compare.noEnglishSummary")}
                      </p>
                      {descriptionMl && (
                        <p lang="ml" className={["type-body-sm muted", styles.wrapText].join(" ")}>
                          {descriptionMl}
                        </p>
                      )}
                      <span className="type-body-sm">
                        <strong>{t("compare.foundZone")}</strong> {locationLabel}
                      </span>
                    </div>

                    <div className={styles.inlineMeta} style={{ marginTop: "auto" }}>
                      {isCurrent ? (
                        <span className="type-label-sm muted">{t("compare.activeItem")}</span>
                      ) : (
                        <RouterLinkButton to={`/search/match/${cand.itemId}`} variant="secondary" size="sm">
                          {t("compare.switchDetails")}
                        </RouterLinkButton>
                      )}
                      <RouterLinkButton to={`/owner/claims/new?item=${cand.itemId}`} variant="primary" size="sm">
                        {t("compare.startClaim")}
                      </RouterLinkButton>
                    </div>
                  </>
                ) : (
                  <p className="type-body-sm muted">
                    {t("compare.unavailableCardBody")}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
