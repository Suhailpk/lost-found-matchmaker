import type { ReactNode } from "react";
import { ImagePreview } from "./ImagePreview";
import styles from "./Images.module.css";

export interface PhotoGridItem {
  id: string;
  src: string | null;
  alt: string;
  caption?: string;
  badge?: ReactNode;
  action?: ReactNode;
}

export interface PhotoGridProps {
  items: PhotoGridItem[];
  emptyMessage?: string;
  className?: string;
}

export function PhotoGrid({
  items,
  emptyMessage = "No approved photographs attached yet.",
  className,
}: PhotoGridProps) {
  if (items.length === 0) {
    return (
      <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
        {emptyMessage}
      </p>
    );
  }

  return (
    <div className={[styles.photoGrid, className ?? ""].filter(Boolean).join(" ")}>
      {items.map((item) => (
        <div key={item.id} className={styles.photoTile}>
          <ImagePreview src={item.src} alt={item.alt} aspectRatio="4/3" />
          {item.caption && (
            <span className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {item.caption}
            </span>
          )}
          {(item.badge || item.action) && (
            <div className={styles.photoTileFooter}>
              {item.badge}
              {item.action}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
