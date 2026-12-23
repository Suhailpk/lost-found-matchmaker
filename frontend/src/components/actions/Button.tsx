import type { ButtonHTMLAttributes, MouseEvent, ReactNode } from "react";
import styles from "./Actions.module.css";

export type ActionVariant =
  | "primary"
  | "secondary"
  | "tertiary"
  | "destructive"
  | "quiet";

export type ActionSize = "sm" | "md" | "lg";

export function getActionClassNames({
  variant = "primary",
  size = "md",
  fullWidth = false,
  iconOnly = false,
  className,
}: {
  variant?: ActionVariant;
  size?: ActionSize;
  fullWidth?: boolean;
  iconOnly?: boolean;
  className?: string;
}): string {
  const sizeClass =
    size === "sm" ? styles.sizeSm : size === "lg" ? styles.sizeLg : styles.sizeMd;

  return [
    styles.control,
    styles[variant],
    iconOnly ? styles.iconButton : sizeClass,
    fullWidth ? styles.fullWidth : "",
    className ?? "",
  ]
    .filter(Boolean)
    .join(" ");
}

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ActionVariant;
  size?: ActionSize;
  /** Shows indeterminate busy state and blocks duplicate click/submit events. */
  busy?: boolean;
  loadingText?: string;
  fullWidth?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

export function Button({
  variant = "primary",
  size = "md",
  type = "button",
  busy = false,
  loadingText,
  disabled = false,
  fullWidth = false,
  leftIcon,
  rightIcon,
  className,
  onClick,
  children,
  ...rest
}: ButtonProps) {
  const isBlocked = disabled || busy;

  function handleClick(event: MouseEvent<HTMLButtonElement>) {
    if (isBlocked) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    onClick?.(event);
  }

  return (
    <button
      type={type}
      disabled={isBlocked}
      aria-busy={busy || undefined}
      onClick={handleClick}
      className={getActionClassNames({ variant, size, fullWidth, className })}
      {...rest}
    >
      {busy ? (
        <span className={styles.spinner} aria-hidden="true" />
      ) : (
        leftIcon
      )}
      <span>{busy && loadingText ? loadingText : children}</span>
      {!busy && rightIcon}
    </button>
  );
}
