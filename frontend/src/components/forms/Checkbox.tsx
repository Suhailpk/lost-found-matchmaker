import type { InputHTMLAttributes } from "react";
import { FieldError } from "./FieldError";
import { useFieldMeta } from "./FormField";
import styles from "./Forms.module.css";

export interface CheckboxProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
  description?: string;
  error?: string;
}

export function Checkbox({
  id,
  label,
  description,
  error,
  className,
  "aria-describedby": ariaDescribedByProp,
  ...rest
}: CheckboxProps) {
  const meta = useFieldMeta({
    id,
    hint: description,
    error,
    describedBy: ariaDescribedByProp,
  });

  return (
    <div className={[styles.field, className ?? ""].filter(Boolean).join(" ")}>
      <label htmlFor={meta.controlId} className={styles.choiceLabel}>
        <input
          id={meta.controlId}
          type="checkbox"
          aria-invalid={meta.hasError || undefined}
          aria-describedby={meta.ariaDescribedBy}
          className={styles.choiceInput}
          {...rest}
        />
        <span className={styles.choiceTextGroup}>
          <span className={styles.choiceTitle}>{label}</span>
          {description && (
            <span id={meta.hintId} className={styles.choiceDesc}>
              {description}
            </span>
          )}
        </span>
      </label>
      <FieldError id={meta.errorId} message={error} />
    </div>
  );
}
