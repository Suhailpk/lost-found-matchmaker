import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Icon, SearchField } from "../components";
import { ArchiveStillLifeFigure } from "../components/brand/ArchiveStillLifeFigure";
import { BRAND } from "../tokens/designTokens";
import styles from "./PublicLandingPage.module.css";

/**
 * Approved Rediscover x The Archive public landing page (Phase 5.3).
 * Renders reliably even when the backend API is offline, avoids fabricated metrics,
 * and enforces existing sign-in boundaries for search and report submission.
 */
export function PublicLandingPage({ signedIn = false }: { signedIn?: boolean }) {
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
              LOST &amp; FOUND MATCHMAKER • LOCAL PILOT
            </span>

            <h1 id="hero-heading" className="type-display-lg">
              Lost something? Let&apos;s find it together.
            </h1>

            <p className={["type-body-lg", styles.lead].join(" ")}>
              Describe what went missing in English, Malayalam, or Manglish—or
              upload a reference photo—to search recovered belongings held in
              custody.
            </p>

            <form className={styles.searchCard} onSubmit={handleSearchSubmit}>
              <SearchField
                label="Describe your belonging"
                value={queryText}
                onChange={setQueryText}
                onSubmitSearch={() => handleSearchSubmit()}
                submitLabel={signedIn ? "Search archive" : "Sign in to search"}
                placeholder="e.g. Brass wristwatch with olive strap, or കറുത്ത വാലറ്റ്"
              />
              <div className={styles.searchCardFooter}>
                <span
                  className="type-body-sm"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  Sign in required to protect claimant privacy and custody records.
                </span>
                <Link to="/owner/reports/new" className={styles.reportLink}>
                  File a lost report →
                </Link>
              </div>
            </form>
          </div>

          <div className={styles.heroMediaCol}>
            <figure className={styles.figureCard}>
              <div className={styles.figureMedia}>
                <ArchiveStillLifeFigure />
              </div>
              <figcaption className={styles.figureCaption}>
                <span
                  className="type-body-sm"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  {BRAND.tagline}
                </span>
                <span
                  className="type-mono-sm"
                  style={{ color: "var(--color-primary)" }}
                >
                  CURATED ARCHIVE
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
                A calm path from loss to recovery.
              </h2>
            </div>
            <div className={styles.workflowIntroBody}>
              <p
                className="type-body-lg"
                style={{ color: "var(--color-on-surface-variant)", maxWidth: "60ch" }}
              >
                Our matching engine helps narrow down recovered items, while
                trained desk staff verify ownership in person before anything is
                released.
              </p>
            </div>
          </div>

          <div className={styles.stepsGrid}>
            <article className={styles.stepItem}>
              <span className={styles.eyebrow}>STEP 01</span>
              <h3 className="type-title-lg">Describe or upload a photo</h3>
              <p
                className="type-body-md"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                Search using natural descriptions in English, Malayalam (
                <span lang="ml">കറുത്ത ലെതർ വാലറ്റ്</span>), or Manglish, a clear
                reference photograph, or both together.
              </p>
            </article>

            <article className={styles.stepItem}>
              <span className={styles.eyebrow}>STEP 02</span>
              <h3 className="type-title-lg">Inspect up to three possible matches</h3>
              <p
                className="type-body-md"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                Review public-safe catalog photographs and approximate recovery
                locations. Private identifying details stay hidden.
              </p>
            </article>

            <article className={styles.stepItem}>
              <span className={styles.eyebrow}>STEP 03</span>
              <h3 className="type-title-lg">Verify ownership &amp; collect</h3>
              <p
                className="type-body-md"
                style={{ color: "var(--color-on-surface-variant)" }}
              >
                Submit a claim with private proof—like a serial number,
                engraving, or contents—for staff review and scheduled handover.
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
              Three ways to search the archive.
            </h2>
            <p
              className="type-body-lg"
              style={{ color: "var(--color-on-surface-variant)" }}
            >
              Whether you remember a small detail, have an old photo on your
              phone, or want to combine both, multilingual preprocessing works
              automatically.
            </p>
          </div>

          <div className={styles.modesCards}>
            <article className={styles.modeCard}>
              <Icon name="notes" size={24} className={styles.modeIcon} />
              <div className={styles.modeTextGroup}>
                <h3 className="type-title-lg">Text search</h3>
                <p
                  className="type-body-md"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  Supports English, Malayalam (<span lang="ml">കറുത്ത ലെതർ വാലറ്റ്</span>),
                  and Manglish naturally with location and date filters.
                </p>
              </div>
            </article>

            <article className={styles.modeCard}>
              <Icon name="photo" size={24} className={styles.modeIcon} />
              <div className={styles.modeTextGroup}>
                <h3 className="type-title-lg">Photo search</h3>
                <p
                  className="type-body-md"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  Upload a previous photo or take a picture of a matching pair.
                  Query images remain transient and are not published.
                </p>
              </div>
            </article>

            <article className={styles.modeCard}>
              <Icon name="layers" size={24} className={styles.modeIcon} />
              <div className={styles.modeTextGroup}>
                <h3 className="type-title-lg">Combined search</h3>
                <p
                  className="type-body-md"
                  style={{ color: "var(--color-on-surface-variant)" }}
                >
                  Pair a reference photograph with written context like
                  scratches, stickers, or where you last had it.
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
              Built for privacy and human verification.
            </h2>
            <p
              className="type-body-lg"
              style={{
                color: "var(--color-on-secondary-container)",
                maxWidth: "60ch",
              }}
            >
              This local pilot uses AI only to surface possible matches—never as
              proof of ownership. Private inventory records, claimant evidence,
              and storage locations are never exposed publicly.
            </p>
          </div>

          <div className={styles.trustAction}>
            <Link to={signedIn ? "/search" : "/sign-in"} className={styles.ctaPrimaryLink}>
              {signedIn ? "Search archive" : "Sign in to begin"}
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
