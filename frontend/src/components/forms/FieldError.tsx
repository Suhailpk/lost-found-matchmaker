import { Icon } from "../icons/Icon";
import styles from "./Forms.module.css";

export interface FieldErrorProps {
  id?: string;
  message?: string;
}

/** Accessible inline validation error paired with icon + text. */
export function FieldError({ id, message }: FieldErrorProps) {
  if (!message) return null;

  return (
    <p id={id} role="alert" className={styles.error}>
      <Icon name="alert-circle" size={16} className={styles.errorIcon} />
      <span>{message}</span>
    </p>
  );
}
