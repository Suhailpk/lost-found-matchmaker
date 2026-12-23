import { useI18n } from "../../i18n";
import styles from "./Feedback.module.css";

export interface SkeletonProps {
  variant?: "text" | "short-text" | "rect" | "card";
  count?: number;
  label?: string;
  className?: string;
}

export function Skeleton({
  variant = "text",
  count = 3,
  label,
  className,
}: SkeletonProps) {
  const { t } = useI18n();
  const blockClass =
    variant === "card"
      ? styles.skeletonCard
      : variant === "rect"
        ? styles.skeletonRect
        : variant === "short-text"
          ? styles.skeletonShort
          : styles.skeletonText;

  return (
    <div
      role="status"
      aria-busy="true"
      aria-label={label ?? t("state.loadingContent")}
      className={[styles.skeletonStack, className ?? ""].filter(Boolean).join(" ")}
    >
      {Array.from({ length: count }).map((_, idx) => (
        <span
          key={idx}
          aria-hidden="true"
          className={[styles.skeletonBlock, blockClass].join(" ")}
        />
      ))}
    </div>
  );
}
