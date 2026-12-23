import type { ReactNode } from "react";
import { MobileDataRow } from "./MobileDataRow";
import styles from "./Content.module.css";

export interface DataTableColumn<T> {
  key: string;
  header: string;
  align?: "left" | "right";
  renderCell: (row: T) => ReactNode;
  hideInMobileFields?: boolean;
}

export interface DataTableProps<T> {
  caption: string;
  columns: DataTableColumn<T>[];
  rows: T[];
  getRowKey: (row: T) => string;
  getMobileTitle?: (row: T) => ReactNode;
  getMobileBadge?: (row: T) => ReactNode;
  getMobileActions?: (row: T) => ReactNode;
  responsiveMode?: "cards" | "scroll";
  emptyState?: ReactNode;
  className?: string;
}

export function DataTable<T>({
  caption,
  columns,
  rows,
  getRowKey,
  getMobileTitle,
  getMobileBadge,
  getMobileActions,
  responsiveMode = "cards",
  emptyState,
  className,
}: DataTableProps<T>) {
  if (rows.length === 0 && emptyState) {
    return <>{emptyState}</>;
  }

  const useMobileCards = responsiveMode === "cards";

  return (
    <div className={className}>
      <div className={[styles.tableShell, useMobileCards ? styles.desktopOnlyTable : ""].filter(Boolean).join(" ")}>
        <div className={styles.tableScroll}>
          <table className={styles.table}>
            <caption className="sr-only">{caption}</caption>
            <thead>
              <tr>
                {columns.map((col) => (
                  <th
                    key={col.key}
                    scope="col"
                    className={col.align === "right" ? styles.alignRight : undefined}
                  >
                    {col.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={getRowKey(row)}>
                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={col.align === "right" ? styles.alignRight : undefined}
                    >
                      {col.renderCell(row)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {useMobileCards && (
        <div className={styles.mobileOnlyRows}>
          {rows.map((row) => {
            const firstCol = columns[0];
            const fields = columns
              .filter((col) => !col.hideInMobileFields && (getMobileTitle || col.key !== firstCol?.key))
              .map((col) => ({
                label: col.header,
                value: col.renderCell(row),
              }));

            return (
              <MobileDataRow
                key={getRowKey(row)}
                title={getMobileTitle ? getMobileTitle(row) : firstCol?.renderCell(row)}
                badge={getMobileBadge?.(row)}
                fields={fields}
                actions={getMobileActions?.(row)}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}
