import type { CatalogItemDetail } from "../../api/catalogApi";
import type { MatchingResultItem } from "../../api/matchingApi";
import { Checkbox, ImagePreview, StatusBadge } from "../../components";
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
          <span className={styles.eyebrow}>Side-by-Side Candidate Check · Max 3</span>
          <h2 id="candidate-compare-heading" className="type-title-lg">
            Compare returned candidates
          </h2>
          <p className="type-body-sm muted">
            Select up to {results.length} returned matches in backend rank order to compare public descriptions, categories, and custody zones without independent scoring.
          </p>
        </div>

        <div className={styles.compareBatchActions}>
          <button type="button" className={styles.textBtnLink} onClick={onSelectAll}>
            Select all eligible
          </button>
          <button type="button" className={styles.textBtnLink} onClick={onClearAll}>
            Clear selection
          </button>
        </div>
      </div>

      <div className={styles.compareCheckStrip} role="group" aria-label="Choose candidates to compare">
        {results.map((cand, index) => {
          const unavailable = Boolean(unavailableItemIds[cand.itemId]);
          const checked = selectedCompareIds.includes(cand.itemId) && !unavailable;
          const live = liveCatalogById[cand.itemId];
          const categoryName = live?.category.nameEn ?? cand.category.nameEn;

          return (
            <div key={cand.itemId} className={styles.compareCheckChip}>
              <Checkbox
                label={`Result ${index + 1} · ${shortRef("ITM", cand.itemId)} (${categoryName})`}
                description={unavailable ? "No longer available in archive" : undefined}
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
          Select at least one returned candidate above to inspect attributes side by side.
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
                    Result {rank} of {results.length} · {shortRef("ITM", cand.itemId)}
                  </span>
                  {unavailable ? (
                    <StatusBadge label="Unavailable" tone="warning" icon="alert-circle" />
                  ) : isCurrent ? (
                    <StatusBadge label="Viewing now" tone="info" icon="check-circle" />
                  ) : (
                    <StatusBadge label="In custody" tone="sage" />
                  )}
                </div>

                {!unavailable ? (
                  <>
                    <ImagePreview
                      src={previewUrl}
                      alt={`Comparison preview of ${category.nameEn}`}
                      aspectRatio="4/3"
                      fallbackLabel="Public preview omitted or unavailable"
                    />
                    <div className={styles.headerBlock} style={{ gap: "var(--space-xs)" }}>
                      <span className="type-label-sm muted">
                        {category.nameMl ? `${category.nameEn} · ${category.nameMl}` : category.nameEn}
                      </span>
                      <p className={["type-body-sm", styles.wrapText].join(" ")}>
                        {descriptionEn || "No English public summary"}
                      </p>
                      {descriptionMl && (
                        <p lang="ml" className={["type-body-sm muted", styles.wrapText].join(" ")}>
                          {descriptionMl}
                        </p>
                      )}
                      <span className="type-body-sm">
                        <strong>Found zone:</strong> {locationLabel}
                      </span>
                    </div>

                    <div className={styles.inlineMeta} style={{ marginTop: "auto" }}>
                      {isCurrent ? (
                        <span className="type-label-sm muted">Active item</span>
                      ) : (
                        <RouterLinkButton to={`/search/match/${cand.itemId}`} variant="secondary" size="sm">
                          Switch to details
                        </RouterLinkButton>
                      )}
                      <RouterLinkButton to={`/owner/claims/new?item=${cand.itemId}`} variant="primary" size="sm">
                        Start claim
                      </RouterLinkButton>
                    </div>
                  </>
                ) : (
                  <p className="type-body-sm muted">
                    This item is no longer available in the public archive.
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
