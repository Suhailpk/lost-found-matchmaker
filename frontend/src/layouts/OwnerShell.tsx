import { useState, type ReactNode } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { BrandMark, Drawer, Icon, IconButton, LanguageSwitcher, StatusBadge } from "../components";
import { useI18n } from "../i18n";
import styles from "./OwnerShell.module.css";

export interface OwnerShellProps {
  /** Development-only visual preview flag; never grants live API access. */
  previewMode?: boolean;
  /** Initials shown only when supplied from a verified session or dev preview fixture. */
  accountLabel?: string;
  children?: ReactNode;
}

export function OwnerShell({
  previewMode = false,
  accountLabel,
  children,
}: OwnerShellProps) {
  const { t } = useI18n();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const resolvedAccountLabel = accountLabel ?? t("public.account");

  const ownerDesktopNav = [
    { label: t("owner.nav.overview"), to: "/owner", end: true },
    { label: t("owner.nav.search"), to: "/search", end: false },
    { label: t("owner.nav.reports"), to: "/owner/reports", end: false },
    { label: t("owner.nav.claims"), to: "/owner/claims", end: false },
  ] as const;

  const ownerMobileTabs = [
    { label: t("owner.mobile.home"), to: "/owner", icon: "inbox" as const, end: true },
    { label: t("owner.mobile.search"), to: "/search", icon: "search" as const, end: false },
    { label: t("owner.mobile.reports"), to: "/owner/reports", icon: "notes" as const, end: false },
    { label: t("owner.mobile.account"), to: "/account", icon: "shield-check" as const, end: false },
  ] as const;

  return (
    <div className={styles.shell}>
      <a href="#owner-main" className="skip-link">
        {t("nav.skipOwner")}
      </a>

      <header className={styles.header}>
        <div className={styles.headerInner}>
          <div className={styles.leftGroup}>
            <Link to={previewMode ? "/__dev/preview/owner" : "/owner"} className={styles.brandLink}>
              <BrandMark compact />
            </Link>

            <nav aria-label={t("owner.navAria")} className={styles.desktopNav}>
              {ownerDesktopNav.map((item) =>
                previewMode ? (
                  <span
                    key={item.to}
                    aria-current={item.to === "/owner" ? "page" : undefined}
                    className={[
                      styles.navLink,
                      item.to === "/owner" ? styles.navLinkActive : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                  >
                    {item.label}
                  </span>
                ) : (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      [styles.navLink, isActive ? styles.navLinkActive : ""]
                        .filter(Boolean)
                        .join(" ")
                    }
                  >
                    {item.label}
                  </NavLink>
                ),
              )}
            </nav>
          </div>

          <div className={styles.rightGroup}>
            <div className={styles.desktopOnlyCta}>
              <LanguageSwitcher compact />
              {previewMode && <StatusBadge label={t("owner.devPreview")} tone="info" />}
              {previewMode ? (
                <span className={styles.ctaButtonLink}>{t("public.reportLost")}</span>
              ) : (
                <Link to="/owner/reports/new" className={styles.ctaButtonLink}>
                  {t("public.reportLost")}
                </Link>
              )}

              <Link
                to={previewMode ? "/__dev/preview/owner" : "/account"}
                className={styles.accountChip}
              >
                <span className={styles.avatarDot} aria-hidden="true">
                  {resolvedAccountLabel.slice(0, 2).toUpperCase()}
                </span>
                <span>{resolvedAccountLabel}</span>
              </Link>
            </div>

            <div className={styles.mobileMenuButton}>
              <IconButton
                ariaLabel={t("owner.openMenu")}
                aria-expanded={drawerOpen}
                aria-controls="owner-secondary-drawer"
                icon={<Icon name="menu" size={20} />}
                onClick={() => setDrawerOpen(true)}
              />
            </div>
          </div>
        </div>
      </header>

      <main id="owner-main" className={styles.main} tabIndex={-1}>
        {children ?? <Outlet />}
      </main>

      <nav aria-label={t("owner.mobileNavAria")} className={styles.bottomNav}>
        {ownerMobileTabs.map((tab) =>
          previewMode ? (
            <span
              key={tab.to}
              aria-current={tab.to === "/owner" ? "page" : undefined}
              className={[
                styles.bottomNavItem,
                tab.to === "/owner" ? styles.bottomNavItemActive : "",
              ]
                .filter(Boolean)
                .join(" ")}
            >
              <Icon name={tab.icon} size={20} />
              <span>{tab.label}</span>
            </span>
          ) : (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                [
                  styles.bottomNavItem,
                  isActive ? styles.bottomNavItemActive : "",
                ]
                  .filter(Boolean)
                  .join(" ")
              }
            >
              <Icon name={tab.icon} size={20} />
              <span>{tab.label}</span>
            </NavLink>
          ),
        )}
      </nav>

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={t("owner.drawerTitle")}
        description={t("owner.drawerDesc")}
      >
        <div style={{ marginBottom: "var(--space-md)" }}>
          <LanguageSwitcher />
        </div>
        <nav
          id="owner-secondary-drawer"
          aria-label={t("owner.secondaryNavAria")}
          className={styles.drawerNavList}
        >
          {!previewMode ? (
            <>
              <Link
                to="/owner/reports/new"
                className={styles.drawerNavLink}
                onClick={() => setDrawerOpen(false)}
              >
                <Icon name="plus" size={18} />
                <span>{t("public.reportLost")}</span>
              </Link>
              <Link
                to="/owner/claims"
                className={styles.drawerNavLink}
                onClick={() => setDrawerOpen(false)}
              >
                <Icon name="shield-check" size={18} />
                <span>{t("owner.nav.claims")}</span>
              </Link>
              <Link
                to="/owner/recovery"
                className={styles.drawerNavLink}
                onClick={() => setDrawerOpen(false)}
              >
                <Icon name="check-circle" size={18} />
                <span>{t("owner.recoveryHistory")}</span>
              </Link>
            </>
          ) : (
            <p className="type-body-sm" style={{ color: "var(--color-on-surface-variant)" }}>
              {t("owner.previewNotice")}
            </p>
          )}
        </nav>
      </Drawer>
    </div>
  );
}
