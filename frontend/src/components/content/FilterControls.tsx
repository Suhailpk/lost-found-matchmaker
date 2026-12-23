import type { ReactNode } from "react";
import { useI18n } from "../../i18n";
import { Button } from "../actions/Button";
import { Icon } from "../icons/Icon";
import styles from "./Content.module.css";

export interface FilterControlsProps {
  ariaLabel?: string;
  children: ReactNode;
  summaryText?: string;
  activeCount?: number;
  onReset?: () => void;
  resetLabel?: string;
  className?: string;
}

export function FilterControls({
  ariaLabel,
  children,
  summaryText,
  activeCount = 0,
  onReset,
  resetLabel,
  className,
}: FilterControlsProps) {
  const { t, tp } = useI18n();

  return (
    <section
      aria-label={ariaLabel ?? t("filter.ariaLabel")}
      className={[styles.filterBox, className ?? ""].filter(Boolean).join(" ")}
    >
      <div className={styles.filterGrid}>{children}</div>
      {(summaryText || onReset) && (
        <div className={styles.filterFooter}>
          <span
            className="type-body-sm"
            style={{ color: "var(--color-on-surface-variant)" }}
          >
            {summaryText ??
              (activeCount > 0
                ? tp("pagination.activeFilters", "pagination.activeFiltersPlural", activeCount)
                : t("pagination.noFilters"))}
          </span>
          {onReset && (
            <Button
              variant="quiet"
              size="sm"
              onClick={onReset}
              disabled={activeCount === 0}
              leftIcon={<Icon name="filter-off" size={16} />}
            >
              {resetLabel ?? t("action.resetAllFilters")}
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
