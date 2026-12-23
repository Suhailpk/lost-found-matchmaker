import { useEffect, useState } from "react";
import { useI18n } from "../../i18n";
import { ImageFallback, getAspectClass, type AspectRatioPreset } from "./ImageFallback";
import styles from "./Images.module.css";

export interface ImagePreviewProps {
  /** Transient File for local preview; object URL is revoked automatically on change/unmount. */
  file?: File | null;
  /** Sanitized remote derivative URL. */
  src?: string | null;
  alt: string;
  aspectRatio?: AspectRatioPreset;
  /** Renders Stitch four-corner recognition brackets around the viewfinder frame. */
  recognitionFrame?: boolean;
  loading?: "eager" | "lazy";
  decoding?: "async" | "auto" | "sync";
  caption?: string;
  fallbackLabel?: string;
  className?: string;
}

export function ImagePreview({
  file = null,
  src = null,
  alt,
  aspectRatio = "4/3",
  recognitionFrame = false,
  loading = "eager",
  decoding = "async",
  caption,
  fallbackLabel,
  className,
}: ImagePreviewProps) {
  const { t } = useI18n();
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    setLoadFailed(false);
    if (!file) {
      setObjectUrl(null);
      return;
    }

    const url = URL.createObjectURL(file);
    setObjectUrl(url);

    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file]);

  useEffect(() => {
    setLoadFailed(false);
  }, [src]);

  const resolvedSrc = objectUrl ?? src;

  const content =
    !resolvedSrc || loadFailed ? (
      <ImageFallback
        aspectRatio={aspectRatio}
        label={fallbackLabel ?? (loadFailed ? t("state.imageLoadError") : undefined)}
      />
    ) : (
      <div className={[styles.frameWrap, getAspectClass(aspectRatio)].join(" ")}>
        <img
          src={resolvedSrc}
          alt={alt}
          className={styles.img}
          loading={loading}
          decoding={decoding}
          onError={() => setLoadFailed(true)}
        />
      </div>
    );

  return (
    <figure className={className}>
      {recognitionFrame ? (
        <div className={styles.recognitionWrap}>
          <span className={styles.cornerTL} aria-hidden="true" />
          <span className={styles.cornerTR} aria-hidden="true" />
          <span className={styles.cornerBL} aria-hidden="true" />
          <span className={styles.cornerBR} aria-hidden="true" />
          {content}
        </div>
      ) : (
        content
      )}
      {caption && <figcaption className={styles.caption}>{caption}</figcaption>}
    </figure>
  );
}
