import { useState, type ReactNode } from "react";
import { Link, Outlet } from "react-router-dom";
import type { SessionState } from "../auth/sessionContract";
import { BrandMark, Drawer, Icon, IconButton, LanguageSwitcher } from "../components";
import { useI18n } from "../i18n";
import { BRAND } from "../tokens/designTokens";
import styles from "./PublicShell.module.css";

export interface PublicShellProps {
  session?: SessionState;
  children?: ReactNode;
}

export function PublicShell({ session, children }: PublicShellProps) {
  const { t } = useI18n();
  const [menuOpen, setMenuOpen] = useState(false);

  const isAuthenticatedHint = session?.status === "authenticated";
  const canEnterStaff =
    session?.status !== "authenticated" ||
    session.capabilities.organizations.some((org) => org.canUseStaffWorkspace);

  const publicNavLinks = [
    { label: t("public.howItWorks"), to: "/#workflow" },
    { label: t("public.searchModes"), to: "/#modes" },
    { label: t("public.trustPrivacy"), to: "/#trust" },
  ] as const;

  return (
    <div className={styles.shell}>
      <a href="#main-content" className="skip-link">
        {t("nav.skipPublic")}
      </a>

      <header className={styles.header}>
        <div className={styles.headerInner}>
          <Link to="/" className={styles.brandLink} aria-label={t("public.homeAria")}>
            <BrandMark compact />
          </Link>

          <nav aria-label={t("public.navAria")} className={styles.desktopNav}>
            {publicNavLinks.map((item) => (
              <Link key={item.to} to={item.to} className={styles.navLink}>
                {item.label}
              </Link>
            ))}
          </nav>

          <div className={styles.desktopActions}>
            <span className={styles.tabletMenuTrigger}>
              <IconButton
                ariaLabel={t("public.openMenu")}
                aria-expanded={menuOpen}
                aria-controls="public-mobile-nav-drawer"
                icon={<Icon name="menu" size={20} />}
                onClick={() => setMenuOpen(true)}
              />
            </span>
            <LanguageSwitcher compact />
            <Link
              to={isAuthenticatedHint ? "/account" : "/sign-in"}
              className={[styles.actionPillLink, styles.actionGhost].join(" ")}
            >
              {isAuthenticatedHint ? t("public.account") : t("public.signIn")}
            </Link>
            <Link
              to="/owner/reports/new"
              className={[styles.actionPillLink, styles.actionPrimary].join(" ")}
            >
              {t("public.reportLost")}
            </Link>
          </div>

          <div className={styles.mobileControls}>
            <Link
              to={isAuthenticatedHint ? "/account" : "/sign-in"}
              className={[styles.actionPillLink, styles.actionGhost].join(" ")}
            >
              {isAuthenticatedHint ? t("public.account") : t("public.signIn")}
            </Link>
            <IconButton
              ariaLabel={t("public.openMenu")}
              aria-expanded={menuOpen}
              aria-controls="public-mobile-nav-drawer"
              icon={<Icon name="menu" size={20} />}
              onClick={() => setMenuOpen(true)}
            />
          </div>
        </div>
      </header>

      <main id="main-content" className={styles.main} tabIndex={-1}>
        {children ?? <Outlet />}
      </main>

      <footer className={styles.footer}>
        <div className={styles.footerInner}>
          <div className={styles.footerBrand}>
            <span
              className="type-title-md"
              style={{ fontFamily: "var(--font-display)", color: "var(--color-primary)" }}
            >
              {BRAND.wordmark}
            </span>
            <span
              className="type-body-sm"
              style={{ color: "var(--color-on-surface-variant)" }}
            >
              {t("brand.tagline")}
            </span>
          </div>

          <nav aria-label={t("public.footerNavAria")} className={styles.footerLinks}>
            <Link to="/#workflow" className={styles.footerLink}>
              {t("public.howItWorks")}
            </Link>
            <Link to="/#trust" className={styles.footerLink}>
              {t("public.privacyVerification")}
            </Link>
            <Link to={isAuthenticatedHint ? "/account" : "/sign-in"} className={styles.footerLink}>
              {isAuthenticatedHint ? t("public.account") : t("public.signIn")}
            </Link>
            {canEnterStaff && (
              <Link to="/staff" className={styles.footerLink}>
                {t("public.staffArchive")}
              </Link>
            )}
            <LanguageSwitcher compact />
          </nav>
        </div>
      </footer>

      <Drawer
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        title={t("public.drawerTitle")}
        description={t("public.drawerDesc")}
      >
        <div style={{ marginBottom: "var(--space-md)" }}>
          <LanguageSwitcher />
        </div>
        <nav
          id="public-mobile-nav-drawer"
          aria-label={t("public.mobileNavAria")}
          className={styles.drawerNavList}
        >
          {publicNavLinks.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className={styles.drawerNavLink}
              onClick={() => setMenuOpen(false)}
            >
              {item.label}
            </Link>
          ))}
          <Link
            to={isAuthenticatedHint ? "/account" : "/sign-in"}
            className={styles.drawerNavLink}
            onClick={() => setMenuOpen(false)}
          >
            {isAuthenticatedHint ? t("public.account") : t("public.signIn")}
          </Link>
          <Link
            to="/owner/reports/new"
            className={styles.drawerNavLink}
            onClick={() => setMenuOpen(false)}
          >
            {t("public.reportLost")}
          </Link>
          {canEnterStaff && (
            <Link
              to="/staff"
              className={styles.drawerNavLink}
              onClick={() => setMenuOpen(false)}
            >
              {t("public.staffEntry")}
            </Link>
          )}
        </nav>
      </Drawer>
    </div>
  );
}
