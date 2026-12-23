import { useId, useState, type ReactElement } from "react";
import styles from "./Overlays.module.css";

export interface TooltipProps {
  content: string;
  placement?: "top" | "bottom";
  /** Trigger element — rendered inline inside accessible focus/hover anchor. */
  children: ReactElement;
  className?: string;
}

export function Tooltip({
  content,
  placement = "top",
  children,
  className,
}: TooltipProps) {
  const tooltipId = useId();
  const [visible, setVisible] = useState(false);

  return (
    <span
      className={[styles.tooltipAnchor, className ?? ""].filter(Boolean).join(" ")}
      aria-describedby={visible ? tooltipId : undefined}
      onMouseEnter={() => setVisible(true)}
      onMouseLeave={() => setVisible(false)}
      onFocus={() => setVisible(true)}
      onBlur={() => setVisible(false)}
      onKeyDown={(e) => {
        if (e.key === "Escape" && visible) {
          e.stopPropagation();
          setVisible(false);
        }
      }}
    >
      {children}
      {visible && (
        <span
          id={tooltipId}
          role="tooltip"
          className={[
            styles.tooltipBubble,
            placement === "bottom" ? styles.tooltipBubbleBelow : "",
          ]
            .filter(Boolean)
            .join(" ")}
        >
          {content}
        </span>
      )}
    </span>
  );
}
