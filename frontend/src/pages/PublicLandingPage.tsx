import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Icon, SearchField } from "../components";
import { ArchiveStillLifeFigure } from "../components/brand/ArchiveStillLifeFigure";
import { useI18n } from "../i18n";
import styles from "./PublicLandingPage.module.css";

/**
 * Approved Rediscover x The Archive public landing page (Phase 5.3).
 * Renders reliably even when the backend API is offline, avoids fabricated metrics,
 * and enforces existing sign-in boundaries for search and report submission.
 */
export function PublicLandingPage({ signedIn = false }: { signedIn?: boolean }) {
  const { t } = useI18n();
  const [queryText, setQueryText] = useState("");
  const navigate = useNavigate();

  function handleSearchSubmit(event?: FormEvent) {
    event?.preventDefault();
    // Do not include user query text or private hints inside navigation URLs.
    navigate(signedIn ? "/search" : "/sign-in?next=%2Fsearch");
  }

  return (
    <div className={styles.page}>
      {/* Hero Section */}
      <section className={[styles.heroSection, styles.reveal].join(" ")} aria-labelledby="hero-heading">
        <div className={styles.heroGrid}>
          <div className={styles.heroCopyCol}>
            <span className={styles.eyebrow}>
              {t("landing.heroEyebrow")}
            </span>

            <h1 id="hero-heading" className="type-display-lg">
              {t("landing.heroTitle")}
            </h1>

            <p className={["type-body-lg", styles.lead].join(" ")}>
              {t("landing.heroLead")}
            </p>

            <form className={styles.searchCard} onSubmit={handleSearchSubmit}>
              <SearchField
                label={t("landing.searchLabel")}
                value={queryText}
                onChange={setQueryText}
                onSubmitSearch={() => handleSearchSubmit()}
                submitLabel={signedIn ? t("landing.searchSubmitAuth") : t("landing.searchSubmitGuest")}
                placeholder={t("landing.searchPlaceholder")}
              />
              <div className={styles.searchCardFooter}>
                <span
                  className="type-body-sm"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {t("landing.privacyHint")}
                </span>
                <Link to="/owner/reports/new" className={styles.reportLink}>
                  {t("landing.fileReportLink")}
                </Link>
              </div>
            </form>
          </div>

          <div className={[styles.heroMediaCol, styles.figureReveal].join(" ")}>
            <figure className={styles.figureCard}>
              <div className={styles.figureMedia}>
                <ArchiveStillLifeFigure />
              </div>
              <figcaption className={styles.figureCaption}>
                <span
                  className="type-body-sm"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {t("brand.tagline")}
                </span>
                <span
                  className="type-mono-sm"
                  style={{ color: "var(--color-primary)" }}
                >
                  {t("landing.curatedArchive")}
                </span>
              </figcaption>
            </figure>
          </div>
        </div>
      </section>

      {/* Recovery Workflow */}
      <section id="workflow" className={styles.workflowSection} aria-labelledby="workflow-heading">
        <div className={styles.container}>
          <div className={styles.workflowIntroGrid}>
            <div className={styles.workflowIntroHead}>
              <h2 id="workflow-heading" className="type-headline-lg">
                {t("landing.workflowHeading")}
              </h2>
            </div>
            <div className={styles.workflowIntroBody}>
              <p
                className="type-body-lg"
                style={{ color: "var(--color-on-surface-variant)", maxWidth: "60ch" }}
              >
                {t("landing.workflowBody")}
              </p>
            </div>
          </div>

          <div className={styles.stepsGrid}>
            <article className={styles.stepItem}>
              <span className={styles.eyebrow}>{t("landing.step1Label")}</span>
              <h3 className="type-title-lg">{t("landing.step1Title")}</h3>
              <p
                className="type-body-md"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                {t("landing.step1Prefix")}
                <span lang="ml">കറുത്ത ലെതർ വാലറ്റ്</span>
                {t("landing.step1Suffix")}
              </p>
            </article>

            <article className={styles.stepItem}>
              <span className={styles.eyebrow}>{t("landing.step2Label")}</span>
              <h3 className="type-title-lg">{t("landing.step2Title")}</h3>
              <p
                className="type-body-md"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                {t("landing.step2Desc")}
              </p>
            </article>

            <article className={styles.stepItem}>
              <span className={styles.eyebrow}>{t("landing.step3Label")}</span>
              <h3 className="type-title-lg">{t("landing.step3Title")}</h3>
              <p
                className="type-body-md"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                {t("landing.step3Desc")}
              </p>
            </article>
          </div>
        </div>
      </section>

      {/* Search Modes & Multilingual Support */}
      <section id="modes" className={styles.modesSection} aria-labelledby="modes-heading">
        <div className={styles.modesGrid}>
          <div className={styles.modesIntro}>
            <h2 id="modes-heading" className="type-headline-lg">
              {t("landing.modesHeading")}
            </h2>
            <p
              className="type-body-lg"
              style={{ color: "var(--color-on-surface-variant)" }}
            >
              {t("landing.modesIntro")}
            </p>
          </div>

          <div className={styles.modesCards}>
            <article className={styles.modeCard}>
              <Icon name="notes" size={24} className={styles.modeIcon} />
              <div className={styles.modeTextGroup}>
                <h3 className="type-title-lg">{t("landing.modeTextTitle")}</h3>
                <p
                  className="type-body-md"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {t("landing.modeTextPrefix")}
                  <span lang="ml">കറുത്ത ലെതർ വാലറ്റ്</span>
                  {t("landing.modeTextSuffix")}
                </p>
              </div>
            </article>

            <article className={styles.modeCard}>
              <Icon name="photo" size={24} className={styles.modeIcon} />
              <div className={styles.modeTextGroup}>
                <h3 className="type-title-lg">{t("landing.modePhotoTitle")}</h3>
                <p
                  className="type-body-md"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {t("landing.modePhotoDesc")}
                </p>
              </div>
            </article>

            <article className={styles.modeCard}>
              <Icon name="layers" size={24} className={styles.modeIcon} />
              <div className={styles.modeTextGroup}>
                <h3 className="type-title-lg">{t("landing.modeCombinedTitle")}</h3>
                <p
                  className="type-body-md"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {t("landing.modeCombinedDesc")}
                </p>
              </div>
            </article>
          </div>
        </div>
      </section>

      {/* Trust & Privacy */}
      <section id="trust" className={styles.trustSection} aria-labelledby="trust-heading">
        <div className={[styles.container, styles.trustGrid].join(" ")}>
          <div className={styles.trustCopy}>
            <h2
              id="trust-heading"
              className="type-headline-md"
              style={{ color: "var(--color-on-secondary-container)" }}
            >
              {t("landing.trustHeading")}
            </h2>
            <p
              className="type-body-lg"
              style={{
                color: "var(--color-on-secondary-container)",
                maxWidth: "60ch",
              }}
            >
              {t("landing.trustDesc")}
            </p>
          </div>

          <div className={styles.trustAction}>
            <Link to={signedIn ? "/search" : "/sign-in"} className={styles.ctaPrimaryLink}>
              {signedIn ? t("landing.searchSubmitAuth") : t("landing.trustCtaGuest")}
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
