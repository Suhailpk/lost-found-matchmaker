import type { ButtonHTMLAttributes, MouseEvent, ReactNode } from "react";
import { getActionClassNames, type ActionVariant } from "./Button";
import styles from "./Actions.module.css";

export interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "aria-label" | "children"> {
  /** Required accessible name for screen readers. */
  ariaLabel: string;
  icon: ReactNode;
  variant?: ActionVariant;
  busy?: boolean;
}

/** Accessible 44x44px icon-only action control requiring an explicit label. */
export function IconButton({
  ariaLabel,
  icon,
  variant = "quiet",
  type = "button",
  busy = false,
  disabled = false,
  className,
  onClick,
  title,
  ...rest
}: IconButtonProps) {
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
      aria-label={ariaLabel}
      title={title ?? ariaLabel}
      disabled={isBlocked}
      aria-busy={busy || undefined}
      onClick={handleClick}
      className={getActionClassNames({ variant, iconOnly: true, className })}
      {...rest}
    >
      {busy ? <span className={styles.spinner} aria-hidden="true" /> : icon}
    </button>
  );
}
