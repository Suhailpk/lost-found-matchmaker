import { useId } from "react";
import { FieldError } from "./FieldError";
import styles from "./Forms.module.css";

export interface RadioOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface RadioGroupProps {
  name: string;
  legend: string;
  options: RadioOption[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  required?: boolean;
  error?: string;
  orientation?: "vertical" | "horizontal";
  variant?: "plain" | "card";
  className?: string;
}

export function RadioGroup({
  name,
  legend,
  options,
  value,
  defaultValue,
  onChange,
  required = false,
  error,
  orientation = "vertical",
  variant = "plain",
  className,
}: RadioGroupProps) {
  const autoId = useId();
  const errorId = error ? `${autoId}-error` : undefined;

  return (
    <fieldset
      aria-invalid={Boolean(error) || undefined}
      aria-describedby={errorId}
      className={[styles.fieldset, className ?? ""].filter(Boolean).join(" ")}
    >
      <legend className={[styles.label, styles.legend].join(" ")}>
        <span>{legend}</span>
        {required && (
          <span
            className={[styles.requirementCue, styles.requirementCueRequired].join(" ")}
          >
            (Required)
          </span>
        )}
      </legend>

      <div
        className={[
          styles.radioList,
          orientation === "horizontal" ? styles.radioListHorizontal : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        {options.map((opt) => {
          const optionId = `${autoId}-${opt.value}`;
          const isChecked = value !== undefined ? value === opt.value : undefined;

          return (
            <label
              key={opt.value}
              htmlFor={optionId}
              className={[
                styles.choiceLabel,
                variant === "card" ? styles.radioCard : "",
                variant === "card" && isChecked ? styles.radioCardChecked : "",
              ]
                .filter(Boolean)
                .join(" ")}
            >
              <input
                id={optionId}
                type="radio"
                name={name}
                value={opt.value}
                checked={isChecked}
                defaultChecked={
                  value === undefined ? defaultValue === opt.value : undefined
                }
                disabled={opt.disabled}
                required={required}
                onChange={(e) => onChange?.(e.target.value)}
                className={styles.choiceInput}
              />
              <span className={styles.choiceTextGroup}>
                <span className={styles.choiceTitle}>{opt.label}</span>
                {opt.description && (
                  <span className={styles.choiceDesc}>{opt.description}</span>
                )}
              </span>
            </label>
          );
        })}
      </div>

      <FieldError id={errorId} message={error} />
    </fieldset>
  );
}
