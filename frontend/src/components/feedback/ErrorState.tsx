import type { ReactNode } from "react";
import { useI18n } from "../../i18n";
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
  eyebrow,
  title,
  description,
  onRetry,
  retryLabel,
  actions,
  className,
}: ErrorStateProps) {
  const { t } = useI18n();

  return (
    <section
      role="alert"
      className={[styles.statePanel, className ?? ""].filter(Boolean).join(" ")}
    >
      <span className={[styles.stateIcon, styles.stateIconError].join(" ")} aria-hidden="true">
        <Icon name="alert-circle" size={24} />
      </span>
      <span className={styles.stateEyebrow}>{eyebrow ?? t("state.errorEyebrow")}</span>
      <h2 className="type-headline-md">{title ?? t("state.errorDefaultTitle")}</h2>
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
              {retryLabel ?? t("action.tryAgain")}
            </Button>
          )}
          {actions}
        </div>
      )}
    </section>
  );
}
