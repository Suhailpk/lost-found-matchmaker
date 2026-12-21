import type { TextareaHTMLAttributes } from "react";
import { FormField, useFieldMeta } from "./FormField";
import styles from "./Forms.module.css";

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  optionalText?: string;
  hint?: string;
  error?: string;
  showCount?: boolean;
  /** Soft character limit indicator without silently truncating Malayalam/mixed input. */
  softMaxLength?: number;
  wrapperClassName?: string;
}

export function Textarea({
  id,
  label,
  required,
  optionalText,
  hint,
  error,
  showCount = false,
  softMaxLength,
  value,
  defaultValue,
  className,
  wrapperClassName,
  "aria-describedby": ariaDescribedByProp,
  "aria-invalid": ariaInvalidProp,
  ...rest
}: TextareaProps) {
  const countIdSuffix = showCount && softMaxLength ? `${id ?? "ta"}-count` : undefined;
  const meta = useFieldMeta({
    id,
    hint,
    error,
    describedBy: [ariaDescribedByProp, countIdSuffix].filter(Boolean).join(" ") || undefined,
  });
  const isInvalid = Boolean(error) || Boolean(ariaInvalidProp);

  const currentLength =
    typeof value === "string"
      ? [...value].length
      : typeof defaultValue === "string"
        ? [...defaultValue].length
        : 0;
  const isOverLimit = softMaxLength !== undefined && currentLength > softMaxLength;

  const textareaEl = (
    <textarea
      id={meta.controlId}
      required={required}
      value={value}
      defaultValue={defaultValue}
      aria-invalid={isInvalid || isOverLimit || undefined}
      aria-describedby={meta.ariaDescribedBy}
      className={[
        styles.textarea,
        isInvalid || isOverLimit ? styles.inputInvalid : "",
        className ?? "",
      ]
        .filter(Boolean)
        .join(" ")}
      {...rest}
    />
  );

  if (!label && !showCount) return textareaEl;

  return (
    <div className={[styles.field, wrapperClassName ?? ""].filter(Boolean).join(" ")}>
      {label ? (
        <FormField
          label={label}
          htmlFor={meta.controlId}
          required={required}
          optionalText={optionalText}
          hint={hint}
          hintId={meta.hintId}
          error={error}
          errorId={meta.errorId}
        >
          {textareaEl}
        </FormField>
      ) : (
        textareaEl
      )}
      {showCount && (
        <div className={styles.textareaMeta}>
          <span
            id={countIdSuffix}
            className={[styles.charCount, isOverLimit ? styles.charCountOver : ""]
              .filter(Boolean)
              .join(" ")}
          >
            {softMaxLength !== undefined
              ? `${currentLength} / ${softMaxLength}`
              : `${currentLength} characters`}
          </span>
        </div>
      )}
    </div>
  );
}
