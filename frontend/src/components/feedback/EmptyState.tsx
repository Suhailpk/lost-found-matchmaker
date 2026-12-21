import type { ReactNode } from "react";
import { Icon, type IconName } from "../icons/Icon";
import styles from "./Feedback.module.css";

export interface EmptyStateProps {
  eyebrow?: string;
  title: string;
  description: string;
  icon?: IconName;
  actions?: ReactNode;
  className?: string;
}

export function EmptyState({
  eyebrow,
  title,
  description,
  icon = "inbox",
  actions,
  className,
}: EmptyStateProps) {
  return (
    <section className={[styles.statePanel, className ?? ""].filter(Boolean).join(" ")}>
      <span className={styles.stateIcon} aria-hidden="true">
        <Icon name={icon} size={24} />
      </span>
      {eyebrow && <span className={styles.stateEyebrow}>{eyebrow}</span>}
      <h2 className="type-headline-md">{title}</h2>
      <p className={["type-body-md", styles.stateDescription].join(" ")}>
        {description}
      </p>
      {actions && <div className={styles.stateActions}>{actions}</div>}
    </section>
  );
}
