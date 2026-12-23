import { useRef, type InputHTMLAttributes } from "react";
import { useI18n } from "../../i18n";
import { Button } from "../actions/Button";
import { Icon } from "../icons/Icon";
import { FormField, useFieldMeta } from "./FormField";
import styles from "./Forms.module.css";

export interface SearchFieldProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "onChange"> {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onClear?: () => void;
  onSubmitSearch?: () => void;
  submitLabel?: string;
  busy?: boolean;
  hint?: string;
  error?: string;
  wrapperClassName?: string;
}

export function SearchField({
  id,
  label,
  value,
  onChange,
  onClear,
  onSubmitSearch,
  submitLabel,
  busy = false,
  hint,
  error,
  placeholder,
  className,
  wrapperClassName,
  "aria-describedby": ariaDescribedByProp,
  ...rest
}: SearchFieldProps) {
  const { t } = useI18n();
  const inputRef = useRef<HTMLInputElement>(null);
  const meta = useFieldMeta({ id, hint, error, describedBy: ariaDescribedByProp });

  function handleClear() {
    onChange("");
    onClear?.();
    inputRef.current?.focus();
  }

  return (
    <FormField
      label={label}
      htmlFor={meta.controlId}
      hint={hint}
      hintId={meta.hintId}
      error={error}
      errorId={meta.errorId}
      className={wrapperClassName}
    >
      <div className={styles.searchRow}>
        <div className={styles.controlWrap}>
          <span className={styles.leadingIcon}>
            <Icon name="search" size={18} />
          </span>
          <input
            ref={inputRef}
            id={meta.controlId}
            type="search"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            placeholder={placeholder ?? t("search.defaultPlaceholder")}
            aria-invalid={meta.hasError || undefined}
            aria-describedby={meta.ariaDescribedBy}
            className={[
              styles.input,
              styles.inputWithIcon,
              value ? styles.inputWithTrailing : "",
              meta.hasError ? styles.inputInvalid : "",
              className ?? "",
            ]
              .filter(Boolean)
              .join(" ")}
            {...rest}
          />
          {value && !rest.disabled && (
            <button
              type="button"
              aria-label={t("action.clearSearchQuery")}
              onClick={handleClear}
              className={styles.clearButton}
            >
              <Icon name="close" size={16} />
            </button>
          )}
        </div>
        {onSubmitSearch && (
          <Button
            type="button"
            variant="primary"
            busy={busy}
            onClick={onSubmitSearch}
            loadingText={t("action.searching")}
          >
            {submitLabel ?? t("action.search")}
          </Button>
        )}
      </div>
    </FormField>
  );
}
