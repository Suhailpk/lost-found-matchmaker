import type { AnchorHTMLAttributes, ReactNode } from "react";
import { getActionClassNames, type ActionSize, type ActionVariant } from "./Button";

export interface LinkButtonProps extends AnchorHTMLAttributes<HTMLAnchorElement> {
  variant?: ActionVariant;
  size?: ActionSize;
  fullWidth?: boolean;
  disabled?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

/** Semantic anchor link styled to match Button tokens and hit targets. */
export function LinkButton({
  variant = "secondary",
  size = "md",
  fullWidth = false,
  disabled = false,
  leftIcon,
  rightIcon,
  href,
  onClick,
  className,
  children,
  ...rest
}: LinkButtonProps) {
  return (
    <a
      href={disabled ? undefined : href}
      aria-disabled={disabled || undefined}
      tabIndex={disabled ? -1 : rest.tabIndex}
      onClick={(event) => {
        if (disabled) {
          event.preventDefault();
          return;
        }
        onClick?.(event);
      }}
      className={getActionClassNames({ variant, size, fullWidth, className })}
      {...rest}
    >
      {leftIcon}
      <span>{children}</span>
      {rightIcon}
    </a>
  );
}
