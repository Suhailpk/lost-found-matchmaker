import type { ReactNode } from "react";
import styles from "./Content.module.css";

export interface MobileDataField {
  label: string;
  value: ReactNode;
}

export interface MobileDataRowProps {
  title: ReactNode;
  badge?: ReactNode;
  fields: MobileDataField[];
  actions?: ReactNode;
  className?: string;
}

/** Stacked mobile row equivalent preserving table columns and primary actions. */
export function MobileDataRow({
  title,
  badge,
  fields,
  actions,
  className,
}: MobileDataRowProps) {
  return (
    <article className={[styles.mobileRowCard, className ?? ""].filter(Boolean).join(" ")}>
      <header className={styles.mobileRowHeader}>
        <div className="type-title-md">{title}</div>
        {badge}
      </header>

      <dl className={styles.mobileFieldList}>
        {fields.map((field) => (
          <div key={field.label} className={styles.mobileFieldItem}>
            <dt>{field.label}</dt>
            <dd>{field.value}</dd>
          </div>
        ))}
      </dl>

      {actions && <div className={styles.mobileRowActions}>{actions}</div>}
    </article>
  );
}
