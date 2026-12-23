import type { ReactNode } from "react";
import styles from "./Content.module.css";

export interface CardProps {
  variant?: "default" | "low" | "interactive" | "accent";
  padding?: "comfortable" | "compact";
  header?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  className?: string;
}

export function Card({
  variant = "default",
  padding = "comfortable",
  header,
  footer,
  children,
  className,
}: CardProps) {
  return (
    <article
      className={[
        styles.card,
        variant === "low" ? styles.cardLow : "",
        variant === "interactive" ? styles.cardInteractive : "",
        variant === "accent" ? styles.cardAccent : "",
        className ?? "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {header && <div className={styles.cardHeader}>{header}</div>}
      <div
        className={[
          styles.cardBody,
          padding === "compact" ? styles.cardBodyCompact : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        {children}
      </div>
      {footer && <footer className={styles.cardFooter}>{footer}</footer>}
    </article>
  );
}
