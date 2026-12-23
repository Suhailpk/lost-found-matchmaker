import type { CSSProperties } from "react";

export type IconName =
  | "search"
  | "search-off"
  | "upload"
  | "notes"
  | "photo"
  | "layers"
  | "check"
  | "check-circle"
  | "alert-triangle"
  | "alert-circle"
  | "info"
  | "clock"
  | "lock"
  | "map-pin"
  | "table"
  | "grid"
  | "plus"
  | "close"
  | "chevron-left"
  | "chevron-right"
  | "chevron-down"
  | "trash"
  | "refresh"
  | "shield-check"
  | "image-off"
  | "inbox"
  | "filter-off"
  | "menu";

export interface IconProps {
  name: IconName;
  size?: number;
  className?: string;
  style?: CSSProperties;
  label?: string;
}

function renderPaths(name: IconName) {
  switch (name) {
    case "search":
      return (
        <>
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </>
      );
    case "search-off":
      return (
        <>
          <path d="M13.5 4.5a6.5 6.5 0 0 1 2.2 10.6" />
          <path d="M6.4 6.4a6.5 6.5 0 0 0 8.7 9.5" />
          <path d="m20 20-3.5-3.5" />
          <path d="m3 3 18 18" />
        </>
      );
    case "upload":
      return (
        <>
          <path d="M12 16V4" />
          <path d="m7 9 5-5 5 5" />
          <path d="M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
        </>
      );
    case "notes":
      return (
        <>
          <path d="M4 6h16" />
          <path d="M4 12h16" />
          <path d="M4 18h10" />
        </>
      );
    case "photo":
      return (
        <>
          <rect x="3" y="5" width="18" height="14" rx="2" />
          <circle cx="8.5" cy="10" r="1.5" />
          <path d="m21 16-5-5-4.5 4.5-2.5-2.5L3 19" />
        </>
      );
    case "layers":
      return (
        <>
          <path d="m12 3 9 4.5-9 4.5L3 7.5 12 3Z" />
          <path d="m3 12 9 4.5 9-4.5" />
          <path d="m3 16.5 9 4.5 9-4.5" />
        </>
      );
    case "check":
      return <path d="m5 12 5 5L20 7" />;
    case "check-circle":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="m8.5 12.2 2.4 2.4 4.8-5.1" />
        </>
      );
    case "alert-triangle":
      return (
        <>
          <path d="M10.3 4.3 2.6 18a1.8 1.8 0 0 0 1.6 2.7h15.6a1.8 1.8 0 0 0 1.6-2.7L13.7 4.3a1.9 1.9 0 0 0-3.4 0Z" />
          <path d="M12 9.5v4" />
          <circle cx="12" cy="16.8" r=".6" fill="currentColor" stroke="none" />
        </>
      );
    case "alert-circle":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v5" />
          <circle cx="12" cy="16.2" r=".7" fill="currentColor" stroke="none" />
        </>
      );
    case "info":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11.5v5" />
          <circle cx="12" cy="8.2" r=".7" fill="currentColor" stroke="none" />
        </>
      );
    case "clock":
      return (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </>
      );
    case "lock":
      return (
        <>
          <rect x="5" y="11" width="14" height="9" rx="2" />
          <path d="M8 11V7.5a4 4 0 0 1 8 0V11" />
        </>
      );
    case "map-pin":
      return (
        <>
          <path d="M12 21s-6-5.3-6-10.2a6 6 0 1 1 12 0C18 15.7 12 21 12 21Z" />
          <circle cx="12" cy="10.5" r="2.2" />
        </>
      );
    case "table":
      return (
        <>
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <path d="M3 10h18" />
          <path d="M9 10v10" />
        </>
      );
    case "grid":
      return (
        <>
          <rect x="4" y="4" width="6.5" height="6.5" rx="1.5" />
          <rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5" />
          <rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5" />
          <rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5" />
        </>
      );
    case "plus":
      return (
        <>
          <path d="M12 5v14" />
          <path d="M5 12h14" />
        </>
      );
    case "close":
      return (
        <>
          <path d="m6 6 12 12" />
          <path d="m18 6-12 12" />
        </>
      );
    case "chevron-left":
      return <path d="m15 18-6-6 6-6" />;
    case "chevron-right":
      return <path d="m9 18 6-6-6-6" />;
    case "chevron-down":
      return <path d="m6 9 6 6 6-6" />;
    case "trash":
      return (
        <>
          <path d="M4 7h16" />
          <path d="M9 7V4h6v3" />
          <path d="M6.5 7l1 12.5A1.5 1.5 0 0 0 9 21h6a1.5 1.5 0 0 0 1.5-1.5L17.5 7" />
        </>
      );
    case "refresh":
      return (
        <>
          <path d="M20 11a8 8 0 0 0-14.3-4.9L4 8" />
          <path d="M4 4v4h4" />
          <path d="M4 13a8 8 0 0 0 14.3 4.9L20 16" />
          <path d="M20 20v-4h-4" />
        </>
      );
    case "shield-check":
      return (
        <>
          <path d="M12 3 5 6v5.5c0 4.5 3 8.2 7 9.5 4-1.3 7-5 7-9.5V6l-7-3Z" />
          <path d="m9 12.2 2.2 2.2 4-4.2" />
        </>
      );
    case "image-off":
      return (
        <>
          <path d="M3 3 21 21" />
          <path d="M10.5 5H19a2 2 0 0 1 2 2v8.5" />
          <path d="M4 8.5V17a2 2 0 0 0 2 2h10.5" />
          <path d="m3 16 4-4 3 3" />
        </>
      );
    case "inbox":
      return (
        <>
          <path d="M4 13h4l2 2.5h4l2-2.5h4" />
          <path d="M5.5 5h13L21 13v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-5L5.5 5Z" />
        </>
      );
    case "filter-off":
      return (
        <>
          <path d="M4 5h16l-5.5 6.5v5l-5 2.5v-7.5L7.5 9" />
          <path d="m3 3 18 18" />
        </>
      );
    case "menu":
      return (
        <>
          <path d="M4 7h16" />
          <path d="M4 12h16" />
          <path d="M4 17h16" />
        </>
      );
  }
}

/** Crisp 1.8px stroke archival icon set with zero runtime icon-font dependencies. */
export function Icon({ name, size = 18, className, style, label }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={label ? undefined : true}
      aria-label={label}
      role={label ? "img" : undefined}
      className={className}
      style={{ flexShrink: 0, ...style }}
    >
      {renderPaths(name)}
    </svg>
  );
}
