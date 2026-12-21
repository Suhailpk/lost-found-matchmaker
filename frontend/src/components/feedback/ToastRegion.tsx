import { Toast, type ToastItem } from "./Toast";
import styles from "./Feedback.module.css";

export interface ToastRegionProps {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
  ariaLabel?: string;
}

export function ToastRegion({
  toasts,
  onDismiss,
  ariaLabel = "Notifications",
}: ToastRegionProps) {
  if (toasts.length === 0) return null;

  return (
    <div
      aria-label={ariaLabel}
      aria-live="polite"
      className={styles.toastRegion}
    >
      {toasts.map((toast) => (
        <Toast key={toast.id} toast={toast} onDismiss={onDismiss} />
      ))}
    </div>
  );
}
