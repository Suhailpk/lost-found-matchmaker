import { useId, useRef, type ReactNode } from "react";
import { useI18n } from "../../i18n";
import { IconButton } from "../actions/IconButton";
import { Icon } from "../icons/Icon";
import { useModalBehavior } from "./useModalBehavior";
import styles from "./Overlays.module.css";

export interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  placement?: "right" | "bottom";
  closeOnBackdropClick?: boolean;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
}

export function Drawer({
  open,
  onClose,
  title,
  description,
  placement = "right",
  closeOnBackdropClick = true,
  children,
  footer,
  className,
}: DrawerProps) {
  const { t } = useI18n();
  const titleId = useId();
  const descriptionId = useId();
  const panelRef = useRef<HTMLDivElement>(null);

  useModalBehavior({ open, onClose, containerRef: panelRef });

  if (!open) return null;

  return (
    <div
      className={[
        styles.drawerBackdrop,
        placement === "bottom" ? styles.drawerBackdropBottom : "",
      ]
        .filter(Boolean)
        .join(" ")}
      onMouseDown={(e) => {
        if (closeOnBackdropClick && e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        tabIndex={-1}
        className={[
          styles.drawerPanel,
          placement === "bottom" ? styles.drawerPanelBottom : "",
          className ?? "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        <div className={styles.header}>
          <div className={styles.titleGroup}>
            <h2 id={titleId} className="type-title-lg">
              {title}
            </h2>
            {description && (
              <p
                id={descriptionId}
                className="type-body-sm"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                {description}
              </p>
            )}
          </div>
          <IconButton
            ariaLabel={t("action.closePanel")}
            icon={<Icon name="close" size={18} />}
            onClick={onClose}
          />
        </div>

        <div className={styles.body}>{children}</div>

        {footer && <div className={styles.footer}>{footer}</div>}
      </div>
    </div>
  );
}
