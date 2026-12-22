import type { ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";
import { getActionClassNames, type ActionSize, type ActionVariant } from "../../components";

export interface RouterLinkButtonProps extends LinkProps {
  variant?: ActionVariant;
  size?: ActionSize;
  fullWidth?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

/** Client-side React Router navigation link styled with exact Button tokens and hit targets. */
export function RouterLinkButton({
  variant = "secondary",
  size = "md",
  fullWidth = false,
  leftIcon,
  rightIcon,
  className,
  children,
  ...rest
}: RouterLinkButtonProps) {
  return (
    <Link
      className={getActionClassNames({ variant, size, fullWidth, className })}
      {...rest}
    >
      {leftIcon}
      <span>{children}</span>
      {rightIcon}
    </Link>
  );
}
