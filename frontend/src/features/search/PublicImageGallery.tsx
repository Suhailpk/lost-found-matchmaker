import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { isValidPublicPreviewUrl } from "../../api/catalogApi";
import { Button, Dialog, Icon, ImageFallback } from "../../components";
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
              alt={`Public archive preview ${boundedIndex + 1} of ${safePreviews.length} for ${labelTarget}`}
              className={styles.galleryMainImg}
              onError={() => {
                markPreviewFailed(activeUrl);
                setZoomOpen(false);
              }}
            />
            <div className={styles.galleryOverlayBar}>
              <span className={styles.galleryCounterPill}>
                Photo {boundedIndex + 1} of {safePreviews.length}
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                leftIcon={<Icon name="search" size={16} />}
                onClick={() => setZoomOpen(true)}
                aria-label={`Enlarge public archive preview ${boundedIndex + 1}`}
              >
                Enlarge preview
              </Button>
            </div>
          </>
        ) : (
          <ImageFallback
            aspectRatio="4/3"
            label={
              safePreviews.length === 0
                ? "Public preview omitted or unavailable"
                : "Public preview image could not be loaded or was revoked."
            }
          />
        )}
      </div>

      {safePreviews.length > 1 && (
        <div
          role="region"
          aria-label="Archive photo thumbnails"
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
                aria-label={`Show public preview ${idx + 1} of ${safePreviews.length}`}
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
                  <span className="type-mono-sm muted">N/A</span>
                ) : (
                  <img
                    src={url}
                    alt={`Thumbnail ${idx + 1} for ${itemTitle}`}
                    className={styles.galleryThumbImg}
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
        title={`Public archive preview (${boundedIndex + 1} of ${safePreviews.length})`}
        description="Sanitized public preview — original intake photos stay restricted to authorized staff."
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
                    aria-label="Previous public preview"
                  >
                    Previous
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => moveIndex(boundedIndex + 1)}
                    aria-label="Next public preview"
                  >
                    Next
                  </Button>
                </>
              )}
            </div>
            <Button type="button" variant="primary" size="sm" onClick={() => setZoomOpen(false)}>
              Close preview
            </Button>
          </div>
        }
      >
        {activeUrl && !failedUrls[activeUrl] ? (
          <figure className={styles.lightboxFigure}>
            <img
              src={activeUrl}
              alt={`Enlarged public archive preview ${boundedIndex + 1} of ${safePreviews.length} for ${labelTarget}`}
              className={styles.lightboxImg}
              onError={() => {
                markPreviewFailed(activeUrl);
                setZoomOpen(false);
              }}
            />
            <figcaption className="type-body-sm muted">{labelTarget}</figcaption>
          </figure>
        ) : (
          <ImageFallback aspectRatio="4/3" label="Public preview unavailable or revoked." />
        )}
      </Dialog>
    </div>
  );
}
