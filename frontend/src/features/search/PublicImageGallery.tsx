import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { isValidPublicPreviewUrl } from "../../api/catalogApi";
import { Button, Dialog, Icon, ImageFallback } from "../../components";
import { useI18n } from "../../i18n";
import styles from "./search.module.css";

export interface PublicImageGalleryProps {
  previews: readonly string[];
  itemTitle: string;
  descriptionSummary: string;
  onPreviewRevoked?: (revokedUrl: string) => void;
}

export function PublicImageGallery({
  previews,
  itemTitle,
  descriptionSummary,
  onPreviewRevoked,
}: PublicImageGalleryProps) {
  const { t, formatNumber } = useI18n();
  const safePreviews = useMemo(
    () => previews.filter((url) => isValidPublicPreviewUrl(url)),
    [previews],
  );
  const previewSignature = safePreviews.join("|");

  const [activeIndex, setActiveIndex] = useState(0);
  const [failedUrls, setFailedUrls] = useState<Record<string, true>>({});
  const [zoomOpen, setZoomOpen] = useState(false);
  const thumbRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    setActiveIndex(0);
    setFailedUrls({});
    setZoomOpen(false);
  }, [previewSignature]);

  const boundedIndex = safePreviews.length > 0 ? Math.min(activeIndex, safePreviews.length - 1) : 0;
  const activeUrl = safePreviews[boundedIndex] ?? null;
  const isActiveRevoked = Boolean(activeUrl && failedUrls[activeUrl]);
  const canRenderStageImage = Boolean(activeUrl && !isActiveRevoked);

  const labelTarget = descriptionSummary.trim() || itemTitle;

  function markPreviewFailed(url: string) {
    setFailedUrls((prev) => (prev[url] ? prev : { ...prev, [url]: true }));
    onPreviewRevoked?.(url);
  }

  function moveIndex(next: number) {
    if (safePreviews.length === 0) return;
    const wrapped = (next + safePreviews.length) % safePreviews.length;
    setActiveIndex(wrapped);
  }

  function handleThumbKeyDown(index: number, event: KeyboardEvent<HTMLButtonElement>) {
    if (safePreviews.length <= 1) return;
    let next: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      next = (index + 1) % safePreviews.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      next = (index - 1 + safePreviews.length) % safePreviews.length;
    } else if (event.key === "Home") {
      next = 0;
    } else if (event.key === "End") {
      next = safePreviews.length - 1;
    }
    if (next !== null) {
      event.preventDefault();
      setActiveIndex(next);
      thumbRefs.current[next]?.focus();
    }
  }

  return (
    <div className={styles.galleryWrap}>
      <div className={styles.galleryStage}>
        {canRenderStageImage && activeUrl ? (
          <>
            <img
              src={activeUrl}
              alt={t("gallery.stageAlt", {
                index: formatNumber(boundedIndex + 1),
                total: formatNumber(safePreviews.length),
                target: labelTarget,
              })}
              className={styles.galleryMainImg}
              decoding="async"
              onError={() => {
                markPreviewFailed(activeUrl);
                setZoomOpen(false);
              }}
            />
            <div className={styles.galleryOverlayBar}>
              <span className={styles.galleryCounterPill}>
                {t("gallery.counterPill", {
                  index: formatNumber(boundedIndex + 1),
                  total: formatNumber(safePreviews.length),
                })}
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                leftIcon={<Icon name="search" size={16} />}
                onClick={() => setZoomOpen(true)}
                aria-label={t("gallery.enlargeAria", { index: formatNumber(boundedIndex + 1) })}
              >
                {t("gallery.enlargeLabel")}
              </Button>
            </div>
          </>
        ) : (
          <ImageFallback
            aspectRatio="4/3"
            label={
              safePreviews.length === 0
                ? t("compare.previewOmitted")
                : t("gallery.revokedFallback")
            }
          />
        )}
      </div>

      {safePreviews.length > 1 && (
        <div
          role="region"
          aria-label={t("gallery.thumbsAria")}
          className={styles.galleryThumbs}
        >
          {safePreviews.map((url, idx) => {
            const selected = idx === boundedIndex;
            const thumbFailed = Boolean(failedUrls[url]);
            return (
              <button
                key={url}
                ref={(el) => {
                  thumbRefs.current[idx] = el;
                }}
                type="button"
                aria-pressed={selected}
                aria-label={t("gallery.thumbAria", {
                  index: formatNumber(idx + 1),
                  total: formatNumber(safePreviews.length),
                })}
                onClick={() => setActiveIndex(idx)}
                onKeyDown={(e) => handleThumbKeyDown(idx, e)}
                className={[
                  styles.galleryThumbBtn,
                  selected ? styles.galleryThumbActive : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
              >
                {thumbFailed ? (
                  <span className="type-mono-sm muted">{t("gallery.thumbNa")}</span>
                ) : (
                  <img
                    src={url}
                    alt={t("gallery.thumbAlt", { index: formatNumber(idx + 1), title: itemTitle })}
                    className={styles.galleryThumbImg}
                    loading="lazy"
                    decoding="async"
                    onError={() => markPreviewFailed(url)}
                  />
                )}
              </button>
            );
          })}
        </div>
      )}

      <Dialog
        open={zoomOpen && canRenderStageImage}
        onClose={() => setZoomOpen(false)}
        title={t("gallery.zoomTitle", {
          index: formatNumber(boundedIndex + 1),
          total: formatNumber(safePreviews.length),
        })}
        description={t("gallery.zoomDesc")}
        size="lg"
        footer={
          <div className={styles.inlineMeta} style={{ width: "100%" }}>
            <div style={{ display: "flex", gap: "var(--space-sm)" }}>
              {safePreviews.length > 1 && (
                <>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => moveIndex(boundedIndex - 1)}
                    aria-label={t("gallery.prevAria")}
                  >
                    {t("action.previous")}
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => moveIndex(boundedIndex + 1)}
                    aria-label={t("gallery.nextAria")}
                  >
                    {t("action.next")}
                  </Button>
                </>
              )}
            </div>
            <Button type="button" variant="primary" size="sm" onClick={() => setZoomOpen(false)}>
              {t("gallery.closePreview")}
            </Button>
          </div>
        }
      >
        {activeUrl && !failedUrls[activeUrl] ? (
          <figure className={styles.lightboxFigure}>
            <img
              src={activeUrl}
              alt={t("gallery.zoomAlt", {
                index: formatNumber(boundedIndex + 1),
                total: formatNumber(safePreviews.length),
                target: labelTarget,
              })}
              className={styles.lightboxImg}
              onError={() => {
                markPreviewFailed(activeUrl);
                setZoomOpen(false);
              }}
            />
            <figcaption className="type-body-sm muted">{labelTarget}</figcaption>
          </figure>
        ) : (
          <ImageFallback aspectRatio="4/3" label={t("gallery.zoomUnavailable")} />
        )}
      </Dialog>
    </div>
  );
}
