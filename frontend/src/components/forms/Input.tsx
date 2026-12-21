import type { InputHTMLAttributes, ReactNode } from "react";
import { FormField, useFieldMeta } from "./FormField";
import styles from "./Forms.module.css";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  optionalText?: string;
  hint?: string;
  error?: string;
  leftIcon?: ReactNode;
  rightAction?: ReactNode;
  wrapperClassName?: string;
}

export function Input({
  id,
  label,
  required,
  optionalText,
  hint,
  error,
  leftIcon,
  rightAction,
  className,
  wrapperClassName,
  "aria-describedby": ariaDescribedByProp,
  "aria-invalid": ariaInvalidProp,
  ...rest
}: InputProps) {
  const meta = useFieldMeta({ id, hint, error, describedBy: ariaDescribedByProp });
  const isInvalid = Boolean(error) || Boolean(ariaInvalidProp);

  const inputEl = (
    <div className={styles.controlWrap}>
      {leftIcon && <span className={styles.leadingIcon}>{leftIcon}</span>}
      <input
        id={meta.controlId}
        required={required}
        aria-invalid={isInvalid || undefined}
        aria-describedby={meta.ariaDescribedBy}
        className={[
          styles.input,
          leftIcon ? styles.inputWithIcon : "",
          rightAction ? styles.inputWithAction : "",
          isInvalid ? styles.inputInvalid : "",
          className ?? "",
        ]
          .filter(Boolean)
          .join(" ")}
        {...rest}
      />
      {rightAction && <span className={styles.trailingAction}>{rightAction}</span>}
    </div>
  );

  if (!label) return inputEl;

  return (
    <FormField
      label={label}
      htmlFor={meta.controlId}
      required={required}
      optionalText={optionalText}
      hint={hint}
      hintId={meta.hintId}
      error={error}
      errorId={meta.errorId}
      className={wrapperClassName}
    >
      {inputEl}
    </FormField>
  );
}
