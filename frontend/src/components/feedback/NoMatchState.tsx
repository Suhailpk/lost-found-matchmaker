import type { ReactNode } from "react";
import { QUERY_COPY } from "../../tokens/designTokens";
import { Icon } from "../icons/Icon";
import styles from "./Feedback.module.css";

export interface NoMatchStateProps {
  eyebrow?: string;
  heading?: string;
  description?: string;
  suggestions?: string[];
  actions?: ReactNode;
  className?: string;
}

const DEFAULT_SUGGESTIONS = [
  "Try simpler color, material, brand, or Malayalam / Manglish words.",
  "Upload a clear, well-lit reference photograph showing distinguishing marks.",
  "Widen your selected custody location or found-date window.",
];

export function NoMatchState({
  eyebrow = "Search Complete",
  heading = QUERY_COPY.noCloseMatchHeading,
  description = "None of the eligible items currently in custody closely matched your query. Newly recovered belongings are logged as custody intakes arrive.",
  suggestions = DEFAULT_SUGGESTIONS,
  actions,
  className,
}: NoMatchStateProps) {
  return (
    <section
      aria-live="polite"
      className={[styles.statePanel, className ?? ""].filter(Boolean).join(" ")}
    >
      <span className={styles.stateIcon} aria-hidden="true">
        <Icon name="search-off" size={24} />
      </span>
      <span className={styles.stateEyebrow}>{eyebrow}</span>
      <h2 className="type-headline-md">{heading}</h2>
      <p className={["type-body-md", styles.stateDescription].join(" ")}>
        {description}
      </p>

      {suggestions.length > 0 && (
        <ul className={styles.stateTips} aria-label="Next steps">
          {suggestions.map((tip) => (
            <li key={tip} className={styles.stateTipItem}>
              <Icon name="info" size={16} />
              <span>{tip}</span>
            </li>
          ))}
        </ul>
      )}

      {actions && <div className={styles.stateActions}>{actions}</div>}
    </section>
  );
}
