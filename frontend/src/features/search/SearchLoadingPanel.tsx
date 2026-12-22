import type { MatchingMode } from "../../api/matchingApi";
import { Button, Icon } from "../../components";
import styles from "./search.module.css";

export interface SearchLoadingPanelProps {
  mode: MatchingMode;
  scopeSummary: string;
  onCancel: () => void;
}

const MODE_LABELS: Record<MatchingMode, string> = {
  text: "Text query",
  image: "Photo query",
  combined: "Combined query",
};

export function SearchLoadingPanel({
  mode,
  scopeSummary,
  onCancel,
}: SearchLoadingPanelProps) {
  return (
    <section
      aria-live="polite"
      aria-label="Search in progress"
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
          {MODE_LABELS[mode]} · {scopeSummary}
        </span>
        <h2 className="type-headline-md">Searching recovered belongings…</h2>
        <p className={["type-body-md", styles.muted].join(" ")}>
          Comparing your query against eligible items currently in custody. Up to three possible matches will be prepared.
        </p>
      </div>

      <div className={styles.stepsCard}>
        <div className={styles.stepRow}>
          <Icon name="check-circle" size={18} style={{ color: "var(--color-success)" }} />
          <span className="type-body-sm">Checking eligible locations and filters…</span>
        </div>
        <div className={styles.stepRow}>
          <Icon name="clock" size={18} style={{ color: "var(--color-primary)" }} />
          <span className="type-body-sm" style={{ color: "var(--color-primary)" }}>
            Running multilingual / visual matching…
          </span>
        </div>
        <div className={styles.stepRow}>
          <Icon name="info" size={18} style={{ color: "var(--color-on-surface-variant)" }} />
          <span className="type-body-sm muted">Preparing up to three public-safe suggestions…</span>
        </div>
      </div>

      <Button variant="secondary" onClick={onCancel}>
        Cancel search
      </Button>

      <p className="type-body-sm muted" style={{ maxWidth: "44ch" }}>
        Cancelling stops waiting in this browser tab. Any request already running on the server completes safely within the request deadline without storing your temporary query.
      </p>
    </section>
  );
}
