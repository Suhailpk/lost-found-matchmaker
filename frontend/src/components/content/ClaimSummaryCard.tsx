import type { ReactNode } from "react";
import { Icon } from "../icons/Icon";
import { Card } from "./Card";
import { StatusBadge, type StatusBadgeTone } from "./StatusBadge";
import styles from "./Content.module.css";

export interface ClaimSummaryCardProps {
  claimRef: string;
  itemTitle: string;
  headingAs?: "h2" | "h3" | "h4";
  statusLabel: string;
  statusTone?: StatusBadgeTone;
  deskLabel: string;
  updatedLabel: string;
  note?: string;
  actions?: ReactNode;
  className?: string;
}

export function ClaimSummaryCard({
  claimRef,
  itemTitle,
  headingAs = "h3",
  statusLabel,
  statusTone = "info",
  deskLabel,
  updatedLabel,
  note,
  actions,
  className,
}: ClaimSummaryCardProps) {
  return (
    <Card
      variant="default"
      padding="compact"
      header={
        <div className={styles.metaRow}>
          <span className={styles.refCode}>{claimRef}</span>
          <StatusBadge label={statusLabel} tone={statusTone} />
        </div>
      }
      footer={
        <div className={styles.metaRow} style={{ width: "100%" }}>
          <span className="type-mono-sm" style={{ color: "var(--color-on-surface-variant)" }}>
            {updatedLabel}
          </span>
          {actions && <div>{actions}</div>}
        </div>
      }
      className={className}
    >
      {headingAs === "h2" ? (
        <h2 className="type-title-md">{itemTitle}</h2>
      ) : headingAs === "h4" ? (
        <h4 className="type-title-md">{itemTitle}</h4>
      ) : (
        <h3 className="type-title-md">{itemTitle}</h3>
      )}
      <div className={styles.locationRow}>
        <Icon name="shield-check" size={16} />
        <span className="type-body-sm">{deskLabel}</span>
      </div>
      {note && (
        <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
          {note}
        </p>
      )}
    </Card>
  );
}
