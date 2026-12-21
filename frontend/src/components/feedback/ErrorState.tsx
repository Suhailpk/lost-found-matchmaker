import type { ReactNode } from "react";
import { Button } from "../actions/Button";
import { Icon } from "../icons/Icon";
import styles from "./Feedback.module.css";

export interface ErrorStateProps {
  eyebrow?: string;
  title?: string;
  description: string;
  onRetry?: () => void;
  retryLabel?: string;
  actions?: ReactNode;
  className?: string;
}

export function ErrorState({
  eyebrow = "Archive Service",
  title = "We could not load this section",
  description,
  onRetry,
  retryLabel = "Try again",
  actions,
  className,
}: ErrorStateProps) {
  return (
    <section
      role="alert"
      className={[styles.statePanel, className ?? ""].filter(Boolean).join(" ")}
    >
      <span className={[styles.stateIcon, styles.stateIconError].join(" ")} aria-hidden="true">
        <Icon name="alert-circle" size={24} />
      </span>
      <span className={styles.stateEyebrow}>{eyebrow}</span>
      <h2 className="type-headline-md">{title}</h2>
      <p className={["type-body-md", styles.stateDescription].join(" ")}>
        {description}
      </p>
      {(onRetry || actions) && (
        <div className={styles.stateActions}>
          {onRetry && (
            <Button
              variant="primary"
              onClick={onRetry}
              leftIcon={<Icon name="refresh" size={16} />}
            >
              {retryLabel}
            </Button>
          )}
          {actions}
        </div>
      )}
    </section>
  );
}
