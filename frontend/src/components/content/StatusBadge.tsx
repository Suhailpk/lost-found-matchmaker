import { Icon, type IconName } from "../icons/Icon";
import styles from "./Content.module.css";

export type StatusBadgeTone =
  | "neutral"
  | "sage"
  | "success"
  | "warning"
  | "error"
  | "info";

export interface StatusBadgeProps {
  label: string;
  tone?: StatusBadgeTone;
  icon?: IconName;
  className?: string;
}

const DEFAULT_ICON_BY_TONE: Record<StatusBadgeTone, IconName> = {
  neutral: "inbox",
  sage: "clock",
  success: "check-circle",
  warning: "alert-triangle",
  error: "alert-circle",
  info: "info",
};

/**
 * Accessible status pill pairing tone fill with explicit icon and visible text.
 * Never used to fabricate or display numeric AI confidence percentages.
 */
export function StatusBadge({
  label,
  tone = "neutral",
  icon,
  className,
}: StatusBadgeProps) {
  const toneClassMap: Record<StatusBadgeTone, string> = {
    neutral: styles.badgeNeutral,
    sage: styles.badgeSage,
    success: styles.badgeSuccess,
    warning: styles.badgeWarning,
    error: styles.badgeError,
    info: styles.badgeInfo,
  };

  return (
    <span className={[styles.badge, toneClassMap[tone], className ?? ""].filter(Boolean).join(" ")}>
      <Icon name={icon ?? DEFAULT_ICON_BY_TONE[tone]} size={14} />
      <span>{label}</span>
    </span>
  );
}
