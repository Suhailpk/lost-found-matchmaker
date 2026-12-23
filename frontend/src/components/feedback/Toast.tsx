import { useI18n } from "../../i18n";
import { IconButton } from "../actions/IconButton";
import { Icon } from "../icons/Icon";
import { ALERT_ICON_MAP, getToneClass, type AlertTone } from "./Alert";
import styles from "./Feedback.module.css";

export interface ToastItem {
  id: string;
  tone?: AlertTone;
  title: string;
  message?: string;
}

export interface ToastProps {
  toast: ToastItem;
  onDismiss: (id: string) => void;
}

export function Toast({ toast, onDismiss }: ToastProps) {
  const { t } = useI18n();
  const tone = toast.tone ?? "info";

  return (
    <div
      role="status"
      className={[styles.toastCard, getToneClass(tone)].join(" ")}
    >
      <div className={styles.alertMain}>
        <Icon name={ALERT_ICON_MAP[tone]} size={18} className={styles.alertIcon} />
        <div className={styles.alertBody}>
          <span className="type-label-lg">{toast.title}</span>
          {toast.message && <span className="type-body-sm">{toast.message}</span>}
        </div>
      </div>

      <IconButton
        ariaLabel={t("action.dismissNamed", { title: toast.title })}
        icon={<Icon name="close" size={16} />}
        onClick={() => onDismiss(toast.id)}
      />
    </div>
  );
}
