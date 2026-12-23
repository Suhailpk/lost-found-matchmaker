import { useI18n } from "../../i18n";
import { PAGINATION_DEFAULTS } from "../../tokens/designTokens";
import { Select } from "../forms/Select";
import { Icon } from "../icons/Icon";
import styles from "./Content.module.css";

export interface PaginationProps {
  page: number;
  pageSize?: number;
  totalItems: number;
  onPageChange: (nextPage: number) => void;
  pageSizeOptions?: readonly number[];
  onPageSizeChange?: (nextPageSize: number) => void;
  ariaLabel?: string;
  className?: string;
}

export function Pagination({
  page,
  pageSize = PAGINATION_DEFAULTS.defaultPageSize,
  totalItems,
  onPageChange,
  pageSizeOptions = PAGINATION_DEFAULTS.pageSizeOptions,
  onPageSizeChange,
  ariaLabel,
  className,
}: PaginationProps) {
  const { t, formatNumber } = useI18n();
  const safePageSize = Math.max(1, pageSize);
  const totalPages = Math.max(1, Math.ceil(totalItems / safePageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);

  const start = totalItems === 0 ? 0 : (safePage - 1) * safePageSize + 1;
  const end = totalItems === 0 ? 0 : Math.min(totalItems, safePage * safePageSize);

  const visiblePages: number[] = [];
  const windowStart = Math.max(1, safePage - 2);
  const windowEnd = Math.min(totalPages, safePage + 2);
  for (let p = windowStart; p <= windowEnd; p += 1) {
    visiblePages.push(p);
  }

  return (
    <nav
      aria-label={ariaLabel ?? t("pagination.ariaLabel")}
      className={[styles.paginationBar, className ?? ""].filter(Boolean).join(" ")}
    >
      <span className={styles.paginationSummary}>
        {totalItems === 0
          ? t("pagination.empty")
          : t("pagination.summary", {
              start: formatNumber(start),
              end: formatNumber(end),
              total: formatNumber(totalItems),
            })}
      </span>

      <div className={styles.paginationControls}>
        {onPageSizeChange && (
          <div className={styles.pageSizeWrap}>
            <span className="type-label-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("pagination.perPage")}
            </span>
            <Select
              aria-label={t("pagination.itemsPerPage")}
              value={String(safePageSize)}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
              options={pageSizeOptions.map((size) => ({
                value: String(size),
                label: String(size),
              }))}
            />
          </div>
        )}

        <button
          type="button"
          className={styles.pageButton}
          disabled={safePage <= 1}
          onClick={() => onPageChange(safePage - 1)}
          aria-label={t("pagination.previousAria")}
        >
          <Icon name="chevron-left" size={16} />
          <span>{t("action.previous")}</span>
        </button>

        {visiblePages.map((p) => (
          <button
            key={p}
            type="button"
            className={[
              styles.pageButton,
              p === safePage ? styles.pageButtonCurrent : "",
            ]
              .filter(Boolean)
              .join(" ")}
            aria-current={p === safePage ? "page" : undefined}
            aria-label={t("pagination.pageAria", { page: p })}
            onClick={() => onPageChange(p)}
          >
            {p}
          </button>
        ))}

        <button
          type="button"
          className={styles.pageButton}
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(safePage + 1)}
          aria-label={t("pagination.nextAria")}
        >
          <span>{t("action.next")}</span>
          <Icon name="chevron-right" size={16} />
        </button>
      </div>
    </nav>
  );
}
