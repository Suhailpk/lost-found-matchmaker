import type { CSSProperties, ReactNode } from "react";
import { useI18n } from "../../i18n";
import { Icon } from "../icons/Icon";
import { ImagePreview } from "../images/ImagePreview";
import { StatusBadge, type StatusBadgeTone } from "./StatusBadge";
import styles from "./Content.module.css";

export interface ItemCardProps {
  referenceCode: string;
  categoryLabel: string;
  title: string;
  headingAs?: "h2" | "h3" | "h4";
  description: string;
  locationLabel: string;
  imageSrc?: string | null;
  imageAlt?: string;
  statusLabel?: string;
  statusTone?: StatusBadgeTone;
  actions?: ReactNode;
  lang?: string;
  className?: string;
  style?: CSSProperties;
}

/**
 * Public-safe found-item summary card aligned with Rediscover x The Archive.
 * Intentionally excludes similarity percentages, raw AI scores, and internal custody shelves.
 */
export function ItemCard({
  referenceCode,
  categoryLabel,
  title,
  headingAs = "h3",
  description,
  locationLabel,
  imageSrc,
  imageAlt,
  statusLabel,
  statusTone = "sage",
  actions,
  lang,
  className,
  style,
}: ItemCardProps) {
  const { t } = useI18n();
  return (
    <article
      className={[styles.card, styles.cardInteractive, styles.itemCard, className ?? ""]
        .filter(Boolean)
        .join(" ")}
      style={style}
    >
      <div className={styles.itemMedia}>
        <ImagePreview
          src={imageSrc ?? null}
          alt={imageAlt ?? t("card.itemImageAlt", { title })}
          aspectRatio="4/3"
          loading="lazy"
          fallbackLabel={t("card.fallbackPhoto")}
        />
      </div>

      <div className={styles.cardBody}>
        <div className={styles.metaRow}>
          <span className={styles.categoryEyebrow}>{categoryLabel}</span>
          <span className={styles.refCode}>{referenceCode}</span>
        </div>

        {headingAs === "h2" ? (
          <h2 className="type-title-lg" lang={lang}>
            {title}
          </h2>
        ) : headingAs === "h4" ? (
          <h4 className="type-title-lg" lang={lang}>
            {title}
          </h4>
        ) : (
          <h3 className="type-title-lg" lang={lang}>
            {title}
          </h3>
        )}

        <p
          className="type-body-md"
          lang={lang}
          style={{ color: "var(--color-on-surface-variant)" }}
        >
          {description}
        </p>

        <div className={styles.locationRow}>
          <Icon name="map-pin" size={16} />
          <span className="type-body-sm">{locationLabel}</span>
        </div>
      </div>

      {(statusLabel || actions) && (
        <footer className={styles.cardFooter}>
          <div>{statusLabel && <StatusBadge label={statusLabel} tone={statusTone} />}</div>
          {actions && <div>{actions}</div>}
        </footer>
      )}
    </article>
  );
}
