import type { ReactNode } from "react";
import { useI18n } from "../../i18n";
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

export function NoMatchState({
  eyebrow,
  heading,
  description,
  suggestions,
  actions,
  className,
}: NoMatchStateProps) {
  const { t } = useI18n();
  const resolvedEyebrow = eyebrow ?? t("state.noMatchEyebrow");
  const resolvedHeading = heading ?? t("state.noMatchHeading");
  const resolvedDescription = description ?? t("state.noMatchDescription");
  const resolvedSuggestions = suggestions ?? [
    t("state.noMatchTip1"),
    t("state.noMatchTip2"),
    t("state.noMatchTip3"),
  ];

  return (
    <section
      aria-live="polite"
      className={[styles.statePanel, className ?? ""].filter(Boolean).join(" ")}
    >
      <span className={styles.stateIcon} aria-hidden="true">
        <Icon name="search-off" size={24} />
      </span>
      <span className={styles.stateEyebrow}>{resolvedEyebrow}</span>
      <h2 className="type-headline-md">{resolvedHeading}</h2>
      <p className={["type-body-md", styles.stateDescription].join(" ")}>
        {resolvedDescription}
      </p>

      {resolvedSuggestions.length > 0 && (
        <ul className={styles.stateTips} aria-label={t("state.noMatchTipsAria")}>
          {resolvedSuggestions.map((tip) => (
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
