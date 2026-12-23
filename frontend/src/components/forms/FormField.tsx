import { useId, type ReactNode } from "react";
import { FieldError } from "./FieldError";
import { FormLabel } from "./FormLabel";
import styles from "./Forms.module.css";

export interface FieldMetaOptions {
  id?: string;
  hint?: string;
  error?: string;
  describedBy?: string;
}

export function useFieldMeta({ id, hint, error, describedBy }: FieldMetaOptions) {
  const autoId = useId();
  const controlId = id ?? `field-${autoId}`;
  const hintId = hint ? `${controlId}-hint` : undefined;
  const errorId = error ? `${controlId}-error` : undefined;
  const ariaDescribedBy =
    [describedBy, hintId, errorId].filter(Boolean).join(" ") || undefined;

  return {
    controlId,
    hintId,
    errorId,
    ariaDescribedBy,
    hasError: Boolean(error),
  };
}

export interface FormFieldProps {
  label: string;
  htmlFor: string;
  required?: boolean;
  optionalText?: string;
  hint?: string;
  hintId?: string;
  error?: string;
  errorId?: string;
  children: ReactNode;
  className?: string;
}

export function FormField({
  label,
  htmlFor,
  required = false,
  optionalText,
  hint,
  hintId,
  error,
  errorId,
  children,
  className,
}: FormFieldProps) {
  return (
    <div className={[styles.field, className ?? ""].filter(Boolean).join(" ")}>
      <FormLabel htmlFor={htmlFor} required={required} optionalText={optionalText}>
        {label}
      </FormLabel>
      {children}
      {hint && (
        <p id={hintId} className={styles.hint}>
          {hint}
        </p>
      )}
      <FieldError id={errorId} message={error} />
    </div>
  );
}
