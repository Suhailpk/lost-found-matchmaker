import { useI18n } from "../../i18n";
import styles from "./Actions.module.css";

export interface LanguageSwitcherProps {
  compact?: boolean;
  className?: string;
}

export function LanguageSwitcher({ compact = false, className }: LanguageSwitcherProps) {
  const { locale, setLocale, t } = useI18n();

  return (
    <div
      role="group"
      aria-label={t("lang.switcherLabel")}
      className={[
        styles.langSwitchGroup,
        compact ? styles.langSwitchCompact : "",
        className ?? "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <button
        type="button"
        lang="en"
        aria-pressed={locale === "en"}
        className={[
          styles.langSwitchOption,
          locale === "en" ? styles.langSwitchActive : "",
        ]
          .filter(Boolean)
          .join(" ")}
        onClick={() => setLocale("en")}
      >
        English
      </button>
      <button
        type="button"
        lang="ml"
        aria-pressed={locale === "ml"}
        className={[
          styles.langSwitchOption,
          locale === "ml" ? styles.langSwitchActive : "",
        ]
          .filter(Boolean)
          .join(" ")}
        onClick={() => setLocale("ml")}
      >
        മലയാളം
      </button>
    </div>
  );
}
