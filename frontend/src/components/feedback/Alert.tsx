import type { ReactNode } from "react";
import { useI18n } from "../../i18n";
import { IconButton } from "../actions/IconButton";
import { Icon, type IconName } from "../icons/Icon";
import styles from "./Feedback.module.css";

export type AlertTone = "info" | "success" | "warning" | "error";

export const ALERT_ICON_MAP: Record<AlertTone, IconName> = {
  info: "info",
  success: "check-circle",
  warning: "alert-triangle",
  error: "alert-circle",
};

export function getToneClass(tone: AlertTone): string {
  switch (tone) {
    case "success":
      return styles.toneSuccess;
    case "warning":
      return styles.toneWarning;
    case "error":
      return styles.toneError;
    default:
      return styles.toneInfo;
  }
}

export interface AlertProps {
  tone?: AlertTone;
  title?: string;
  children: ReactNode;
  actions?: ReactNode;
  onDismiss?: () => void;
  className?: string;
}

export function Alert({
  tone = "info",
  title,
  children,
  actions,
  onDismiss,
  className,
}: AlertProps) {
  const { t } = useI18n();
  const role = tone === "error" || tone === "warning" ? "alert" : "status";

  return (
    <section
      role={role}
      className={[styles.alert, getToneClass(tone), className ?? ""]
        .filter(Boolean)
        .join(" ")}
    >
      <div className={styles.alertMain}>
        <Icon name={ALERT_ICON_MAP[tone]} size={20} className={styles.alertIcon} />
        <div className={styles.alertBody}>
          {title && <h3 className="type-label-lg">{title}</h3>}
          <div className="type-body-sm">{children}</div>
        </div>
      </div>

      {(actions || onDismiss) && (
        <div className={styles.alertActions}>
          {actions}
          {onDismiss && (
            <IconButton
              ariaLabel={t("action.dismissNotice")}
              icon={<Icon name="close" size={16} />}
              onClick={onDismiss}
            />
          )}
        </div>
      )}
    </section>
  );
}
