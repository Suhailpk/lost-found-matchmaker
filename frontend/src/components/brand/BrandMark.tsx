import { useI18n } from "../../i18n";
import { BRAND, COLOR_TOKENS } from "../../tokens/designTokens";
import styles from "./BrandMark.module.css";

export interface BrandMarkProps {
  /** Compact mode hides optional tagline and reduces spacing for dense headers. */
  compact?: boolean;
  /** Icon-only renders solely the 4-bracket recognition frame mark. */
  iconOnly?: boolean;
  /** Shows the approved Stitch tagline beneath the wordmark. */
  showTagline?: boolean;
  /** Visual surface contrast mode. */
  tone?: "default" | "inverse";
  size?: number;
  className?: string;
}

/**
 * Primary visual identity for matchmaker.:
 * Four corner recognition brackets framing a centered terracotta diamond.
 */
export function BrandMark({
  compact = false,
  iconOnly = false,
  showTagline = false,
  tone = "default",
  size = 28,
  className,
}: BrandMarkProps) {
  const { t } = useI18n();
  const bracketStroke =
    tone === "inverse" ? COLOR_TOKENS.archiveWhite : COLOR_TOKENS.forestInk;

  return (
    <span
      className={[
        styles.lockup,
        tone === "inverse" ? styles.lockupInverse : "",
        compact ? styles.lockupCompact : "",
        className ?? "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 28 28"
        fill="none"
        aria-hidden={iconOnly ? undefined : true}
        role={iconOnly ? "img" : undefined}
        aria-label={iconOnly ? t("brand.fullName") : undefined}
      >
        <path
          d="M2 8V4C2 2.89543 2.89543 2 4 2H8"
          stroke={bracketStroke}
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path
          d="M20 2H24C25.1046 2 26 2.89543 26 4V8"
          stroke={bracketStroke}
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path
          d="M2 20V24C2 25.1046 2.89543 26 4 26H8"
          stroke={bracketStroke}
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path
          d="M20 26H24C25.1046 26 26 25.1046 26 24V20"
          stroke={bracketStroke}
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <rect
          x="10"
          y="10"
          width="8"
          height="8"
          rx="2"
          transform="rotate(45 14 14)"
          fill={COLOR_TOKENS.burntTerracotta}
        />
      </svg>
      {!iconOnly && (
        <span className={styles.textGroup}>
          <span className={styles.wordmark}>{BRAND.wordmark}</span>
          {showTagline && !compact && (
            <span className={styles.tagline}>{t("brand.tagline")}</span>
          )}
        </span>
      )}
    </span>
  );
}
