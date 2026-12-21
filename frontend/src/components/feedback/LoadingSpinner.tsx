import styles from "./Feedback.module.css";

export interface LoadingSpinnerProps {
  label?: string;
  size?: "md" | "lg";
  className?: string;
}

/** Accessible indeterminate loader — never displays ungrounded confidence or % values. */
export function LoadingSpinner({
  label = "Searching recovered archive items...",
  size = "md",
  className,
}: LoadingSpinnerProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      className={[
        styles.spinnerWrap,
        size === "lg" ? styles.spinnerLarge : "",
        className ?? "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <span className={styles.spinnerCircle} aria-hidden="true" />
      <span className="type-body-md">{label}</span>
    </div>
  );
}
