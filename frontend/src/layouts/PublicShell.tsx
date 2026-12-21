import { useState, type ReactNode } from "react";
import { Link, Outlet } from "react-router-dom";
import type { SessionState } from "../auth/sessionContract";
import { BrandMark, Drawer, Icon, IconButton } from "../components";
import { BRAND } from "../tokens/designTokens";
import styles from "./PublicShell.module.css";

export interface PublicShellProps {
  session?: SessionState;
  children?: ReactNode;
}

const PUBLIC_NAV_LINKS = [
  { label: "How it works", to: "/#workflow" },
  { label: "Search modes", to: "/#modes" },
  { label: "Trust & privacy", to: "/#trust" },
] as const;

export function PublicShell({ session, children }: PublicShellProps) {
  const [menuOpen, setMenuOpen] = useState(false);

  const isAuthenticatedHint = session?.status === "authenticated";
  const canEnterStaff = session?.status !== "authenticated" ||
    session.capabilities.organizations.some(org => org.canUseStaffWorkspace);

  return (
    <div className={styles.shell}>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <header className={styles.header}>
        <div className={styles.headerInner}>
          <Link to="/" className={styles.brandLink} aria-label={`${BRAND.wordmark} home`}>
            <BrandMark compact />
          </Link>

          <nav aria-label="Public navigation" className={styles.desktopNav}>
            {PUBLIC_NAV_LINKS.map((item) => (
              <Link key={item.to} to={item.to} className={styles.navLink}>
                {item.label}
              </Link>
            ))}
          </nav>

          <div className={styles.desktopActions}>
            <span className={styles.tabletMenuTrigger}>
              <IconButton
                ariaLabel="Open navigation menu"
                aria-expanded={menuOpen}
                aria-controls="public-mobile-nav-drawer"
                icon={<Icon name="menu" size={20} />}
                onClick={() => setMenuOpen(true)}
              />
            </span>
            <Link
              to={isAuthenticatedHint ? "/account" : "/sign-in"}
              className={[styles.actionPillLink, styles.actionGhost].join(" ")}
            >
              {isAuthenticatedHint ? "Account" : "Sign in"}
            </Link>
            <Link
              to="/owner/reports/new"
              className={[styles.actionPillLink, styles.actionPrimary].join(" ")}
            >
              Report lost item
            </Link>
          </div>

          <div className={styles.mobileControls}>
            <Link
              to={isAuthenticatedHint ? "/account" : "/sign-in"}
              className={[styles.actionPillLink, styles.actionGhost].join(" ")}
            >
              {isAuthenticatedHint ? "Account" : "Sign in"}
            </Link>
            <IconButton
              ariaLabel="Open navigation menu"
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
              {BRAND.tagline}
            </span>
          </div>

          <nav aria-label="Footer navigation" className={styles.footerLinks}>
            <Link to="/#workflow" className={styles.footerLink}>
              How it works
            </Link>
            <Link to="/#trust" className={styles.footerLink}>
              Privacy &amp; verification
            </Link>
            <Link to={isAuthenticatedHint ? "/account" : "/sign-in"} className={styles.footerLink}>
              {isAuthenticatedHint ? "Account" : "Sign in"}
            </Link>
            {canEnterStaff && <Link to="/staff" className={styles.footerLink}>Staff archive</Link>}
          </nav>
        </div>
      </footer>

      <Drawer
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        title="Navigation"
        description="Public recovery guide and account entry"
      >
        <nav
          id="public-mobile-nav-drawer"
          aria-label="Mobile public navigation"
          className={styles.drawerNavList}
        >
          {PUBLIC_NAV_LINKS.map((item) => (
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
            {isAuthenticatedHint ? "Account" : "Sign in"}
          </Link>
          <Link
            to="/owner/reports/new"
            className={styles.drawerNavLink}
            onClick={() => setMenuOpen(false)}
          >
            Report lost item
          </Link>
          {canEnterStaff && <Link
            to="/staff"
            className={styles.drawerNavLink}
            onClick={() => setMenuOpen(false)}
          >
            Staff archive entry
          </Link>}
        </nav>
      </Drawer>
    </div>
  );
}
