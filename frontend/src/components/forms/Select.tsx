import type { SelectHTMLAttributes } from "react";
import { Icon } from "../icons/Icon";
import { FormField, useFieldMeta } from "./FormField";
import styles from "./Forms.module.css";

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  optionalText?: string;
  hint?: string;
  error?: string;
  options?: SelectOption[];
  placeholder?: string;
  wrapperClassName?: string;
}

export function Select({
  id,
  label,
  required,
  optionalText,
  hint,
  error,
  options,
  placeholder,
  children,
  className,
  wrapperClassName,
  "aria-describedby": ariaDescribedByProp,
  "aria-invalid": ariaInvalidProp,
  ...rest
}: SelectProps) {
  const meta = useFieldMeta({ id, hint, error, describedBy: ariaDescribedByProp });
  const isInvalid = Boolean(error) || Boolean(ariaInvalidProp);

  const selectEl = (
    <div className={styles.controlWrap}>
      <select
        id={meta.controlId}
        required={required}
        aria-invalid={isInvalid || undefined}
        aria-describedby={meta.ariaDescribedBy}
        className={[
          styles.select,
          isInvalid ? styles.inputInvalid : "",
          className ?? "",
        ]
          .filter(Boolean)
          .join(" ")}
        {...rest}
      >
        {placeholder && (
          <option value="" disabled={required}>
            {placeholder}
          </option>
        )}
        {options
          ? options.map((opt) => (
              <option key={opt.value} value={opt.value} disabled={opt.disabled}>
                {opt.label}
              </option>
            ))
          : children}
      </select>
      <span className={styles.selectChevron} aria-hidden="true">
        <Icon name="chevron-down" size={16} />
      </span>
    </div>
  );

  if (!label) return selectEl;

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
      {selectEl}
    </FormField>
  );
}
