import { useI18n } from "../../i18n";
import { Icon } from "../icons/Icon";
import styles from "./Images.module.css";

export type AspectRatioPreset = "4/3" | "1/1" | "16/9";

export function getAspectClass(ratio: AspectRatioPreset = "4/3"): string {
  switch (ratio) {
    case "1/1":
      return styles.ratio1x1;
    case "16/9":
      return styles.ratio16x9;
    default:
      return styles.ratio4x3;
  }
}

export interface ImageFallbackProps {
  label?: string;
  aspectRatio?: AspectRatioPreset;
  className?: string;
}

/** Accessible archival placeholder when an item has no approved photo or loading fails. */
export function ImageFallback({
  label,
  aspectRatio = "4/3",
  className,
}: ImageFallbackProps) {
  const { t } = useI18n();
  const resolvedLabel = label ?? t("card.fallbackPhoto");
  return (
    <div
      className={[styles.frameWrap, getAspectClass(aspectRatio), className ?? ""]
        .filter(Boolean)
        .join(" ")}
    >
      <div className={styles.fallback} role="img" aria-label={resolvedLabel}>
        <Icon name="image-off" size={24} />
        <span className={styles.fallbackLabel}>{resolvedLabel}</span>
      </div>
    </div>
  );
}
