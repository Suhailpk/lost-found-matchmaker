import type { MatchingMode } from "../../api/matchingApi";
import { Button, Icon } from "../../components";
import { useI18n } from "../../i18n";
import styles from "./search.module.css";

export interface SearchLoadingPanelProps {
  mode: MatchingMode;
  scopeSummary: string;
  onCancel: () => void;
}

export function SearchLoadingPanel({
  mode,
  scopeSummary,
  onCancel,
}: SearchLoadingPanelProps) {
  const { t, translateDynamicKey } = useI18n();
  const modeLabel = translateDynamicKey(`search.loading.mode.${mode}`, mode);

  return (
    <section
      aria-live="polite"
      aria-label={t("search.loading.ariaLabel")}
      className={styles.loadingPanel}
    >
      <div className={styles.recognitionMark} aria-hidden="true">
        <svg width="88" height="88" viewBox="0 0 88 88" fill="none">
          <path d="M8 24V14C8 10.6863 10.6863 8 14 8H24" stroke="#1D4035" strokeWidth="3" strokeLinecap="round" />
          <path d="M64 8H74C77.3137 8 80 10.6863 80 14V24" stroke="#1D4035" strokeWidth="3" strokeLinecap="round" />
          <path d="M8 64V74C8 77.3137 10.6863 80 14 80H24" stroke="#1D4035" strokeWidth="3" strokeLinecap="round" />
          <path d="M64 80H74C77.3137 80 80 77.3137 80 74V64" stroke="#1D4035" strokeWidth="3" strokeLinecap="round" />
        </svg>
        <div className={styles.pulseDiamond} />
      </div>

      <div className={styles.headerBlock}>
        <span className={styles.eyebrow}>
          {modeLabel} · {scopeSummary}
        </span>
        <h2 className="type-headline-md">{t("search.loading.heading")}</h2>
        <p className={["type-body-md", styles.muted].join(" ")}>
          {t("search.loading.desc")}
        </p>
      </div>

      <div className={styles.stepsCard}>
        <div className={styles.stepRow}>
          <Icon name="check-circle" size={18} style={{ color: "var(--color-success)" }} />
          <span className="type-body-sm">{t("search.loading.step1")}</span>
        </div>
        <div className={styles.stepRow}>
          <Icon name="clock" size={18} style={{ color: "var(--color-primary)" }} />
          <span className="type-body-sm" style={{ color: "var(--color-primary)" }}>
            {t("search.loading.step2")}
          </span>
        </div>
        <div className={styles.stepRow}>
          <Icon name="info" size={18} style={{ color: "var(--color-on-surface-variant)" }} />
          <span className="type-body-sm muted">{t("search.loading.step3")}</span>
        </div>
      </div>

      <Button variant="secondary" onClick={onCancel}>
        {t("search.loading.cancel")}
      </Button>

      <p className="type-body-sm muted" style={{ maxWidth: "44ch" }}>
        {t("search.loading.footnote")}
      </p>
    </section>
  );
}
