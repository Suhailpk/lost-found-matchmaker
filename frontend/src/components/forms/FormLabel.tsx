import type { ReactNode } from "react";
import styles from "./Forms.module.css";

export interface FormLabelProps {
  htmlFor?: string;
  children: ReactNode;
  required?: boolean;
  optionalText?: string;
  className?: string;
}

/** Accessible form label with visible text cues for required/optional fields. */
export function FormLabel({
  htmlFor,
  children,
  required = false,
  optionalText,
  className,
}: FormLabelProps) {
  return (
    <div className={[styles.labelRow, className ?? ""].filter(Boolean).join(" ")}>
      <label htmlFor={htmlFor} className={styles.label}>
        <span>{children}</span>
        {required && (
          <span
            className={[styles.requirementCue, styles.requirementCueRequired].join(" ")}
          >
            (Required)
          </span>
        )}
        {!required && optionalText && (
          <span className={styles.requirementCue}>{optionalText}</span>
        )}
      </label>
    </div>
  );
}
